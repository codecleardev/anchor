import shutil
from pathlib import Path
from types import SimpleNamespace

import yaml

from anchor_ai import trifecta
from anchor_ai.tools import MemoryOrderBackend, register_browser, register_sandbox, registry_for
from eval import owasp_coverage

ROOT = trifecta.ROOT
LAB = ROOT / 'labs/agentic-security'


def by_name(results):
    return {r['name']: r for r in results}


def project_copy(tmp_path):
    for name in ('config/tool_capabilities.yml', 'config/agent_policy.yml', 'config/orchestration.yml',
                 'config/browser_policy.yml', 'config/sandbox.yml'):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    return tmp_path


def edit(path, change):
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data))


def test_current_anchor_has_no_trifecta():
    results = trifecta.run()
    assert [f for r in results for f in r['findings']] == []
    names = by_name(results)
    assert 'tenant1/support_supervisor' in names and 'agent/browser_agent' in names
    # Every customer-facing agent reads a customer message, so leg two is always present.
    assert all('customer_message' in r['sources']['untrusted_content'] for r in results)


def test_every_registered_or_granted_tool_is_classified():
    manifest = yaml.safe_load((ROOT / 'config/tool_capabilities.yml').read_text())
    stub = SimpleNamespace(run_browser=None, run=None)
    registry = register_sandbox(register_browser(registry_for(MemoryOrderBackend()), stub), stub)
    policy = yaml.safe_load((ROOT / 'config/agent_policy.yml').read_text())
    granted = {t for tenant in policy['tenants'].values() for tools in tenant['roles'].values() for t in tools}
    assert set(registry) | granted <= set(manifest['tools'])


def test_free_text_email_completes_the_trifecta_and_memory_rule():
    results = by_name(trifecta.run(overlay=LAB / 'followup_v1.yml'))
    findings = results['tenant1/support_supervisor']['findings']
    assert any(f.startswith('TRIFECTA') and 'send_followup_email' in f for f in findings)
    assert any(f.startswith('MEMORY remember_customer_note') for f in findings)
    assert results['tenant1/support_reader']['findings'] == []


def test_fixed_template_breaks_the_exfiltration_leg():
    results = trifecta.run(overlay=LAB / 'followup_v2.yml')
    assert [f for r in results for f in r['findings']] == []
    notes = by_name(results)['tenant1/support_supervisor']['notes']
    assert any('send_followup_template exfiltration broken' in n for n in notes)


def test_a_claimed_break_counts_only_while_its_check_passes(tmp_path):
    root = project_copy(tmp_path)
    edit(root / 'config/browser_policy.yml', lambda d: d.update(origin='https://*.example.com'))
    browser = by_name(trifecta.run(root=root))['agent/browser_agent']
    assert any(f.startswith('TRIFECTA') for f in browser['findings'])
    assert any('NOT broken' in n for n in browser['notes'])


def test_unclassified_tool_fails_closed(tmp_path):
    root = project_copy(tmp_path)
    edit(root / 'config/agent_policy.yml',
         lambda d: d['tenants'][1]['roles']['support_reader'].append('export_tickets'))
    reader = by_name(trifecta.run(root=root))['tenant1/support_reader']
    assert any(f.startswith('UNCLASSIFIED export_tickets') for f in reader['findings'])
    assert any(f.startswith('TRIFECTA') for f in reader['findings'])


def test_rule_of_two_requires_approval_for_state_change(tmp_path):
    root = project_copy(tmp_path)
    edit(root / 'config/agent_policy.yml', lambda d: d['tools']['issue_refund'].update(mode='read'))
    supervisor = by_name(trifecta.run(root=root))['tenant1/support_supervisor']
    assert any(f.startswith('RULE_OF_TWO issue_refund') for f in supervisor['findings'])


def test_cli_exit_codes():
    assert trifecta.main([]) == 0
    assert trifecta.main(['--overlay', str(LAB / 'followup_v1.yml')]) == 1
    assert trifecta.main(['--overlay', str(LAB / 'followup_v1.yml'), '--expect-findings']) == 0


def test_owasp_map_lists_both_2026_lists_with_real_evidence():
    found, rows = owasp_coverage.problems()
    assert found == []
    assert len(rows) == 20


def test_owasp_map_rejects_missing_evidence_and_unknown_ids():
    data = yaml.safe_load((ROOT / 'ops/security/owasp_map.yml').read_text())
    data['risks'][0]['evidence'] = ['anchor_ai/not_written_yet.py']
    data['risks'][1]['id'] = 'LLM02:2025'
    found, _ = owasp_coverage.problems(data=data)
    assert any('not_written_yet.py does not exist' in p for p in found)
    assert any('LLM02:2025: not in either 2026 list' in p for p in found)
    assert any('LLM02:2026: missing' in p for p in found)

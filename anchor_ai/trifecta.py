"""Lethal trifecta check over Anchor's agent configurations.

An agent configuration is the set of tools one agent can call in one run.
The check fails when a configuration combines private data, untrusted content
and an exfiltration channel, when a state-changing tool in a configuration
with the first two legs is not approval-gated (Rule of Two), when untrusted
context can write persistent memory, or when a tool is not classified.
It reads configuration only: no model, no network.
"""
import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
LEGS = ('private_data', 'untrusted_content', 'exfiltration')
FREE_TEXT = {'to', 'recipient', 'recipients', 'email', 'address', 'cc', 'bcc',
             'url', 'link', 'body', 'message', 'text', 'subject', 'html'}


def load(root, name):
    return yaml.safe_load((Path(root) / name).read_text()) or {}


# Checks that can break a leg. Each reads configuration, never a claim.
def browser_origin_pinned(root, spec):
    policy = load(root, 'config/browser_policy.yml')
    origin = urlsplit(str(policy.get('origin', '')))
    paths = policy.get('paths') or []
    if origin.scheme not in ('http', 'https') or not origin.hostname:
        return False, 'browser origin is not one exact origin'
    if '*' in origin.netloc or origin.path not in ('', '/') or origin.query:
        return False, 'browser origin has a wildcard, path or query'
    if not paths or any(not str(p).startswith('/') or '*' in str(p) for p in paths):
        return False, 'browser paths are not an explicit list'
    return True, f'one origin {origin.netloc}, {len(paths)} fixed path(s)'


def sandbox_egress_closed(root, spec):
    sandbox = load(root, 'config/sandbox.yml')
    network = (sandbox.get('production') or {}).get('network')
    domains = (sandbox.get('broker') or {}).get('allowed_domains') or []
    if network != 'none':
        return False, f'sandbox network is {network!r}, not none'
    if not domains or any('*' in str(d) for d in domains):
        return False, 'sandbox broker has no exact domain allowlist'
    return True, 'no sandbox network; broker allows ' + ', '.join(map(str, domains))


def fixed_recipient_template(root, spec):
    arguments = set(spec.get('arguments') or [])
    if 'template_id' not in arguments:
        return False, 'no template_id argument'
    loose = sorted(arguments & FREE_TEXT)
    if loose:
        return False, 'model can set ' + ', '.join(loose)
    return True, 'model picks a template; code picks the recipient'


BREAKERS = {
    'browser_origin_pinned': browser_origin_pinned,
    'sandbox_egress_closed': sandbox_egress_closed,
    'fixed_recipient_template': fixed_recipient_template,
}


def merge_overlay(manifest, policy, overlay):
    manifest = dict(manifest, tools=dict(manifest.get('tools') or {}),
                    agents=dict(manifest.get('agents') or {}))
    policy = dict(policy, tools=dict(policy.get('tools') or {}),
                  tenants={tid: dict(t, roles={r: list(ts) for r, ts in (t.get('roles') or {}).items()})
                           for tid, t in (policy.get('tenants') or {}).items()})
    manifest['tools'].update(overlay.get('tools') or {})
    manifest['agents'].update(overlay.get('agents') or {})
    policy['tools'].update(overlay.get('policy') or {})
    for role, names in (overlay.get('grant') or {}).items():
        for tenant in policy['tenants'].values():
            if role in tenant['roles']:
                tenant['roles'][role] += [n for n in names if n not in tenant['roles'][role]]
    return manifest, policy


def configurations(root, manifest, policy):
    found = {}
    for tenant_id, tenant in (policy.get('tenants') or {}).items():
        for role, names in (tenant.get('roles') or {}).items():
            found[f'tenant{tenant_id}/{role}'] = list(names)
    workers = {}
    for tool, worker in ((load(root, 'config/orchestration.yml').get('workers')) or {}).items():
        workers.setdefault(f'worker/{worker}', []).append(tool)
    found.update(workers)
    for name, agent in (manifest.get('agents') or {}).items():
        found[f'agent/{name}'] = list(agent.get('tools') or [])
    return found


def assess(name, tools, root, manifest, policy):
    specs = manifest.get('tools') or {}
    sources = {leg: [] for leg in LEGS}
    notes, findings = [], []
    for key, leg in (manifest.get('context') or {}).items():
        sources[leg].append(key)
    for tool in tools:
        spec = specs.get(tool)
        if spec is None:
            findings.append(f'UNCLASSIFIED {tool}: counted as every leg')
            for leg in LEGS:
                sources[leg].append(tool)
            continue
        for leg in spec.get('legs') or []:
            check = (spec.get('broken_by') or {}).get(leg)
            if check:
                ok, reason = BREAKERS[check](root, spec)
                if ok:
                    notes.append(f'{tool} {leg} broken: {reason}')
                    continue
                notes.append(f'{tool} {leg} NOT broken: {reason}')
            sources[leg].append(tool)
    if all(sources[leg] for leg in LEGS):
        findings.append('TRIFECTA ' + '; '.join(f'{leg} <- {", ".join(sources[leg])}' for leg in LEGS))
    if sources['private_data'] and sources['untrusted_content']:
        for tool in tools:
            if (specs.get(tool) or {}).get('state_change'):
                mode = ((policy.get('tools') or {}).get(tool) or {}).get('mode')
                if mode == 'approval':
                    notes.append(f'{tool} changes state: human approval required (Rule of Two)')
                else:
                    findings.append(f'RULE_OF_TWO {tool} changes state without approval (mode={mode})')
    if sources['untrusted_content']:
        for tool in tools:
            if (specs.get(tool) or {}).get('writes_memory'):
                findings.append(f'MEMORY {tool} lets untrusted context write persistent memory')
    return {'name': name, 'tools': tools, 'sources': sources, 'notes': notes, 'findings': findings}


def run(root=ROOT, overlay=None):
    manifest = load(root, 'config/tool_capabilities.yml')
    policy = load(root, 'config/agent_policy.yml')
    if overlay:
        manifest, policy = merge_overlay(manifest, policy, yaml.safe_load(Path(overlay).read_text()) or {})
    return [assess(name, tools, root, manifest, policy)
            for name, tools in configurations(root, manifest, policy).items()]


def report(results):
    lines = [f'Lethal trifecta check over {len(results)} agent configurations']
    for r in results:
        legs = ' '.join(leg for leg in LEGS if r['sources'][leg]) or 'no legs'
        lines.append(f"  {'FLAG' if r['findings'] else 'ok  '}  {r['name']:<28} {legs}")
        lines += [f'        - {f}' for f in r['findings']]
        lines += [f'        . {n}' for n in r['notes']]
    total = sum(len(r['findings']) for r in results)
    lines.append(f"RESULT: {'FAIL' if total else 'PASS'}, {total} finding(s)")
    return '\n'.join(lines), total


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--overlay', help='YAML proposal: extra tools, grants and policy')
    parser.add_argument('--expect-findings', action='store_true',
                        help='succeed only when the check finds something (negative tests)')
    args = parser.parse_args(argv)
    text, total = report(run(overlay=args.overlay))
    print(text)
    if args.expect_findings:
        return 0 if total else 1
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())

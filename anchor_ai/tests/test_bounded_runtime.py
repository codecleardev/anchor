import asyncio
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from anchor_ai.runtime import ContextError

spec = importlib.util.spec_from_file_location('bounded_scenario', 'bin/run_agent_scenario.py')
scenario = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scenario)


def ticket(**changes):
    value = json.loads(Path('anchor_ai/tests/fixtures/refund_ticket.json').read_text())
    return dict(value, **changes)


def run(runtime, token='worker', **changes):
    return asyncio.run(runtime.execute(token, ticket(**changes)))


def test_pause_restart_restores_memory_budgets_and_single_refund(tmp_path):
    runtime, backend = scenario.make_runtime(tmp_path)
    paused = run(runtime)
    assert paused['status'] == 'awaiting_approval'
    assert backend.count() == 0
    assert len(paused['memory']) == 3
    assert paused['escalation']['attempts'][-1]['action'] == 'issue_refund'
    restored, backend = scenario.make_runtime(tmp_path)
    restored.review('reviewer', 'refund-104', True)
    done = run(restored, operation='resume')
    assert done['status'] == 'completed'
    assert done['memory'][:3] == paused['memory']
    assert done['key'] == paused['key']
    assert done['steps'] == paused['steps'] == 4
    assert done['tokens'] == paused['tokens'] == 32
    assert done['calls'] == paused['calls'] + 1 == 4
    assert backend.count() == 1
    assert run(restored, operation='resume')['status'] == 'completed'
    assert backend.count() == 1


class ProcessDied(BaseException):
    pass


def test_crash_after_backend_commit_reuses_pending_key_and_budget(tmp_path):
    runtime, backend = scenario.make_runtime(tmp_path)
    run(runtime)
    runtime.review('reviewer', 'refund-104', True)
    original = backend.call

    async def crash(scope, action, args, key):
        await original(scope, action, args, key)
        raise ProcessDied()

    backend.call = crash
    with pytest.raises(ProcessDied):
        run(runtime, operation='resume')
    assert backend.count() == 1
    restarted, backend = scenario.make_runtime(tmp_path)
    done = run(restarted, operation='resume')
    assert done['status'] == 'completed'
    assert done['calls'] == 4
    assert done['tokens'] == 32
    assert backend.count() == 1


@pytest.mark.parametrize('token', [None, '', 'forged'])
def test_context_rejected_before_state_or_adapters(tmp_path, token):
    runtime, backend = scenario.make_runtime(tmp_path)
    runtime.load = lambda *args: pytest.fail('state accessed before identity verification')
    runtime.retrieve = lambda *args: pytest.fail('retrieval accessed before identity verification')
    with pytest.raises(ContextError):
        run(runtime, token=token)
    assert backend.count() == 0


def test_other_tenant_cannot_restore_memory_or_approve(tmp_path):
    runtime, backend = scenario.make_runtime(tmp_path)
    run(runtime)
    with pytest.raises(ContextError):
        run(runtime, token='other', operation='resume')
    with pytest.raises(ContextError):
        runtime.review('reader', 'refund-104', True)
    assert backend.count() == 0


def test_http_boundary_rejects_missing_or_unverified_context(tmp_path, monkeypatch):
    from anchor_ai.app import app
    runtime, backend = scenario.make_runtime(tmp_path)
    monkeypatch.setenv('ANCHOR_AI_SECRET', 'test-secret')
    monkeypatch.setattr(app.state, 'bounded_agent_runtime', runtime, raising=False)
    # No lifespan startup is needed to exercise this isolated route.
    with TestClient(app, raise_server_exceptions=True) as client:
        headers = {'X-Anchor-Secret': 'test-secret'}
        assert client.post('/v1/agent', json=ticket(), headers=headers).status_code == 403
        headers['X-Anchor-Context'] = 'forged'
        assert client.post('/v1/agent', json=ticket(), headers=headers).status_code == 403
        headers['X-Anchor-Context'] = 'worker'
        assert client.post('/v1/agent', json=ticket(), headers=headers).status_code == 200
    assert backend.count() == 0


def test_guardrail_decision_is_autonomy_execution_run(tmp_path, monkeypatch):
    from anchor_ai.autonomy import ExecutionRun
    asked = []
    real = ExecutionRun.admit

    async def spy(self, scope, name, arguments, **options):
        asked.append(name)
        return await real(self, scope, name, arguments, **options)

    monkeypatch.setattr(ExecutionRun, 'admit', spy)
    runtime, backend = scenario.make_runtime(tmp_path / 'spy')
    assert run(runtime)['status'] == 'awaiting_approval'
    order = [name for i, name in enumerate(asked) if i == 0 or asked[i - 1] != name]
    assert order == ['retrieve', 'lookup_order', 'check_refund', 'issue_refund']

    async def deny(self, scope, name, arguments, **options):
        return 'policy_denied', None

    # If the real guardrail says no, the runtime must not reach any adapter.
    monkeypatch.setattr(ExecutionRun, 'admit', deny)
    blocked, backend = scenario.make_runtime(tmp_path / 'deny')
    blocked.retrieve = lambda *args: pytest.fail('retrieval ran after the guardrail denied it')
    denied = run(blocked)
    assert denied['status'] == 'denied'
    assert denied['attempts'][-1]['allowed'] is False
    assert backend.count() == 0


def test_attempted_steps_are_logged_through_memory_store(tmp_path):
    from anchor_ai.memory import MemoryStore
    runtime, backend = scenario.make_runtime(tmp_path)
    paused = run(runtime)
    store = MemoryStore(runtime.path + '.memory')
    try:
        steps = [row['summary'] for row in store.recent_steps(1, 104)]
        assert store.recent_steps(2, 104) == []
    finally:
        store.close()
    assert steps == ['refund-104 retrieve: success', 'refund-104 lookup_order: success',
                     'refund-104 check_refund: success']
    # The handoff a reviewer reads carries the log read back from MemoryStore.
    assert paused['escalation']['recent_steps'] == steps

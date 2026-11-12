import asyncio
import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from anchor_ai import observability
from anchor_ai.checkpoints import CheckpointStore, signed_token
from anchor_ai.composed_runtime import ComposedOfflineRuntime
from anchor_ai.mcp import McpClient, local_fixture
from anchor_ai.orchestration import MilestoneUnavailable, run_milestone
from anchor_ai.runtime import ContextError
from anchor_ai.sandbox import SandboxService

SECRET = 'local-composed-tests-secret-at-least-32-bytes'
R17 = {'run_id': 'R-17', 'operation': 'start', 'ticket_type': 'multi-step refund',
       'message': 'Order A100 is late. Reach me at pat@example.test. Propose a refund; do not issue it.',
       'order_id': 'A100', 'amount_cents': 300}


@pytest.fixture(scope='module')
def server():
    # The real loopback MCP sample server from the MCP lesson (port 4000).
    with local_fixture():
        yield


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setenv('ANCHOR_APPROVAL_SECRET', SECRET)
    path = tmp_path / 'workflow.sqlite3'
    # Same two tables as the Rails migration from the LangGraph lesson.
    with sqlite3.connect(path) as db:
        db.executescript('''
            CREATE TABLE agent_checkpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id INTEGER NOT NULL, conversation_id INTEGER NOT NULL,
                thread_id TEXT NOT NULL UNIQUE, action_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', context_json TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE agent_approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_checkpoint_id INTEGER NOT NULL UNIQUE REFERENCES agent_checkpoints(id),
                tenant_id INTEGER NOT NULL, actor_id TEXT NOT NULL,
                action_key TEXT NOT NULL, nonce TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'approved',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        ''')
    return path


def token(tenant=1, **changes):
    claims = {'tenant_id': tenant, 'actor_id': 'local-reviewer', 'role': 'refund_reviewer',
              'conversation_id': 17, 'exp': int(time.time()) + 600}
    claims.update(changes)
    return signed_token(claims, SECRET)


def rows(path):
    with sqlite3.connect(path) as db:
        return db.execute('SELECT thread_id, status, context_json FROM agent_checkpoints').fetchall()


def test_r17_crosses_mcp_sandbox_and_the_graph_checkpoint(server, database, monkeypatch):
    records = []
    monkeypatch.setattr(observability, 'SINK', records.append)
    result = asyncio.run(ComposedOfflineRuntime(database).execute(token(), R17))
    assert result['status'] == 'awaiting_approval' and result['refund_issued'] is False
    # MCP: the sample server answered over the real protocol connection.
    mcp = next(r for r in records if r['name'] == 'python.mcp')
    assert mcp['status'] == 'ok' and mcp['mcp_server_id'] == 'local_orders'
    assert result['order']['status'] == 'delivered'
    # Sandbox: a child process really ran, and the result says what it is not.
    sandbox = next(r for r in records if r['name'] == 'python.sandbox')
    assert sandbox['sandbox_exit_reason'] == 'exited'
    assert result['sandbox'] == {'exit_reason': 'exited', 'backend': 'rehearsal',
                                 'container_isolation_verified': False}
    # LangGraph: a new store instance reads the saved, redacted handoff.
    saved = CheckpointStore(database).inspect(result['thread_id'], token())
    assert saved['status'] == 'pending'
    context = json.loads(saved['context_json'])
    assert context == result['handoff']
    assert any('order A100 is delivered' in line for line in context['evidence'])
    assert any('input_valid' in line for line in context['evidence'])
    assert 'pat@example.test' not in saved['context_json']
    print('R-17 composed offline:', json.dumps({k: result[k] for k in (
        'status', 'refund_issued', 'sandbox', 'integrations', 'missing_for_release')}))


def test_each_real_component_is_required(server, database, monkeypatch):
    # No sandbox readiness: the ticket stops and no handoff is written.
    blocked = ComposedOfflineRuntime(database, sandbox=SandboxService(rehearsal=False))
    with pytest.raises(MilestoneUnavailable, match='sandbox_unavailable'):
        asyncio.run(blocked.execute(token(), R17))
    assert rows(database) == []

    # MCP call fails: the ticket stops before the sandbox and the graph.
    async def unreachable(self, *args, **kwargs):
        raise ConnectionError('mcp server unreachable')

    monkeypatch.setattr(McpClient, 'invoke', unreachable)
    ran = []
    sandbox = SandboxService(rehearsal=True)
    monkeypatch.setattr(sandbox, 'execute_fixture', lambda *a, **k: ran.append(a))
    with pytest.raises(MilestoneUnavailable, match='local_mcp_unavailable'):
        asyncio.run(ComposedOfflineRuntime(database, sandbox=sandbox).execute(token(), R17))
    assert ran == [] and rows(database) == []


def test_identity_comes_only_from_the_signed_token(server, database):
    runtime = ComposedOfflineRuntime(database)
    for bad in ('forged', token(role='customer'), token(conversation_id='17')):
        with pytest.raises(ContextError):
            asyncio.run(runtime.execute(bad, R17))
    assert rows(database) == []


def test_release_boundary_still_refuses_this_runtime(database, monkeypatch):
    from anchor_ai.app import app
    runtime = ComposedOfflineRuntime(database)
    assert runtime.integrations < {
        'cited_retrieval', 'durable_specialist_handoff', 'local_mcp',
        'isolated_sandbox', 'redacted_human_handoff'}
    with pytest.raises(MilestoneUnavailable, match='orchestration_integration_missing'):
        asyncio.run(run_milestone(runtime, token(), R17))
    monkeypatch.setenv('ANCHOR_AI_SECRET', 'test-secret')
    monkeypatch.setattr(app.state, 'multi_agent_runtime', runtime, raising=False)
    with TestClient(app) as client:
        response = client.post('/v1/multi_agent', json=R17, headers={
            'X-Anchor-Secret': 'test-secret', 'X-Anchor-Context': token()})
    assert response.status_code == 503
    assert rows(database) == []

"""Offline composition for the multi-agent milestone: ticket R-17 crosses three real modules.

    MCP lesson      -> McpClient reads the order from the loopback sample server
    sandbox lesson  -> SandboxService runs the approved diagnostic script (rehearsal mode)
    LangGraph lesson-> start_refund runs triage and saves the redacted handoff checkpoint

Nothing here is a stand-in for those modules. What is missing is declared, not faked:
retrieval is not wired, and the rehearsal sandbox is not container isolation.
"""
import asyncio
import json

from anchor_ai.autonomy import load_policy
from anchor_ai.checkpoints import CheckpointStore, actor_claims
from anchor_ai.contracts import AgentRequest, ToolCall, ToolScope
from anchor_ai.graphs import start_refund
from anchor_ai.mcp import McpClient
from anchor_ai.observability import span
from anchor_ai.orchestration import MILESTONE_INTEGRATIONS, MilestoneUnavailable
from anchor_ai.runtime import ContextError
from anchor_ai.sandbox import SandboxService
from anchor_ai.tools import MemoryOrderBackend, dispatch, registry_for


class ComposedOfflineRuntime:
    # Only what this runtime really does. run_milestone needs all five
    # MILESTONE_INTEGRATIONS, so it still refuses this runtime.
    integrations = frozenset({'local_mcp', 'durable_specialist_handoff',
                              'redacted_human_handoff'})

    def __init__(self, checkpoint_path, *, mcp_client=None, sandbox=None):
        self.checkpoint_path = str(checkpoint_path)
        self.mcp_client = mcp_client or McpClient('local_orders')
        self.sandbox = sandbox or SandboxService(rehearsal=True)

    def identity(self, token):
        # The signed token from the LangGraph lesson is the only source of scope.
        try:
            claims = actor_claims(token)
        except PermissionError:
            raise ContextError('unverified_execution_context') from None
        conversation_id = claims.get('conversation_id')
        if type(conversation_id) is not int or conversation_id <= 0:
            raise ContextError('unverified_execution_context')
        return claims['tenant_id'], conversation_id

    async def execute(self, token, request):
        tenant_id, conversation_id = self.identity(token)
        ticket = AgentRequest.model_validate(request)
        if not ticket.message.strip():
            raise ValueError('message_required')
        with span('python.composed_runtime', stage='orchestration',
                  tenant_id=tenant_id, conversation_id=conversation_id):
            # 1. MCP: the guarded dispatcher sends lookup_order to the sample server.
            reader = ToolScope(tenant_id=tenant_id, conversation_id=conversation_id)
            registry = registry_for(MemoryOrderBackend(), mcp_client=self.mcp_client)
            lookup = await dispatch(ToolCall(
                call_id=ticket.run_id + '_lookup', name='lookup_order',
                arguments={'order_id': ticket.order_id}), registry, reader)
            if not lookup['payload']['ok']:
                raise MilestoneUnavailable('local_mcp_unavailable')
            order = lookup['payload']['data']

            # 2. Sandbox: the approved script runs in a limited child process.
            agent = ToolScope(tenant_id=tenant_id, conversation_id=conversation_id,
                              role='support_agent')
            diagnostic = await self.sandbox.run(scope=agent, confirmed=True, dry_run=False)
            if diagnostic['exit_reason'] != 'exited':
                raise MilestoneUnavailable('sandbox_unavailable')
            isolation = self.sandbox.readiness()

            # 3. LangGraph: triage runs, then the graph stops at the human approval
            #    checkpoint with the evidence from steps 1 and 2 saved and redacted.
            limit = load_policy()['tenants'][tenant_id]['refund_ceiling_cents']
            thread = await asyncio.to_thread(start_refund, self.checkpoint_path, {
                'tenant_id': tenant_id, 'conversation_id': conversation_id,
                'order_id': ticket.order_id, 'amount_cents': ticket.amount_cents,
                'limit_cents': limit, 'messages': [ticket.message],
                'evidence': [
                    'MCP lookup_order: order %s is %s' % (order['order_id'], order['status']),
                    'Sandbox diagnostic (rehearsal): ' + diagnostic['output'].strip()],
            }, token)
            saved = CheckpointStore(self.checkpoint_path).inspect(thread, token)
        return {
            'run_id': ticket.run_id, 'status': 'awaiting_approval', 'refund_issued': False,
            'thread_id': thread, 'action_key': saved['action_key'], 'order': order,
            'sandbox': {'exit_reason': diagnostic['exit_reason'],
                        'backend': isolation['backend'],
                        'container_isolation_verified': isolation['container_isolation_verified']},
            'handoff': json.loads(saved['context_json']),
            'integrations': sorted(self.integrations),
            'missing_for_release': sorted(MILESTONE_INTEGRATIONS - self.integrations),
        }

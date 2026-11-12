"""Anchor's order-status MCP server, built on the official MCP Python SDK.

Start it as a module: python3 -m anchor_ai.order_server. Running the file by
its path would put anchor_ai/ first on sys.path, and Anchor's own
anchor_ai/mcp.py would then hide the SDK package, which is also named mcp.
"""
import argparse
import math
import os
import sys
import threading
import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .contracts import ToolScope
from .mcp_auth import REQUIRED_SCOPE, JwtVerifier
from .tools import MemoryOrderBackend

OrderId = Annotated[str, Field(pattern=r'^A[0-9]{1,12}$',
                               description='Anchor order number, for example A100')]
RETURNS_POLICY = ('Returns: unused items within 30 days of delivery. Refunds go back '
                  'to the original payment method and need agent approval.')
backend = MemoryOrderBackend()


class TenantRateLimit:
    """A token bucket per tenant: up to `burst` calls at once, refilled at
    `per_minute`. One tenant's runaway agent cannot use up another's share."""

    def __init__(self, per_minute=60, burst=10, clock=time.monotonic):
        self.rate = per_minute / 60.0          # calls refilled per second
        self.burst = burst
        self.clock = clock
        self.buckets = {}                      # tenant -> (tokens left, last time)
        self.lock = threading.Lock()

    def wait_seconds(self, tenant):
        """Spend one call. Returns 0 if allowed, else the seconds to wait."""
        with self.lock:
            now = self.clock()
            tokens, last = self.buckets.get(tenant, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            allowed = tokens >= 1
            self.buckets[tenant] = (tokens - 1 if allowed else tokens, now)
            return 0.0 if allowed else (1 - tokens) / self.rate


limiter = TenantRateLimit()


class OrderStatus(BaseModel):
    """The tool's promised output. Contact details never leave the server."""
    model_config = ConfigDict(extra='forbid')
    order_id: str = Field(pattern=r'^A[0-9]{1,12}$')
    status: Literal['delivered', 'processing']
    refund_eligible: bool


def current_tenant() -> int:
    """The tenant comes from the credential, never from tool arguments."""
    token = get_access_token()
    if token is not None:    # Streamable HTTP: a verified OAuth access token
        tenant = (token.claims or {}).get('tenant_id')
    else:                    # stdio: the host set this when it launched us
        tenant = os.environ.get('ANCHOR_MCP_TENANT_ID')
    try:
        return int(tenant)
    except (TypeError, ValueError):
        raise ToolError('no tenant is bound to this request') from None


async def lookup_order(order_id: OrderId) -> OrderStatus:
    """Return the status of one order that belongs to the caller's tenant."""
    tenant = current_tenant()
    wait = limiter.wait_seconds(tenant)
    if wait:
        raise ToolError(f'too many order lookups; retry in {math.ceil(wait)} s')
    scope = ToolScope(tenant_id=tenant, conversation_id=1)
    if not backend.owns(scope, {'order_id': order_id}):
        raise ToolError(f'order {order_id} was not found for this tenant')
    row = await backend.lookup_order(scope=scope, order_id=order_id)
    refund = await backend.check_refund(scope=scope, order_id=order_id)
    return OrderStatus(order_id=row['order_id'], status=row['status'],
                       refund_eligible=refund['eligible'])


def returns_policy() -> str:
    """The returns policy agents quote to customers."""
    return RETURNS_POLICY


def investigate_order(order_id: OrderId) -> str:
    """A prepared request a support agent can pick from a menu."""
    return (f'Look up order {order_id} with lookup_order. Quote '
            'orders://policies/returns only if the customer asks about a return. '
            'Never promise a refund.')


def build_server(*, resource_url=None, issuer=None, public_key_pem=None):
    """One server definition for both transports; HTTP adds OAuth."""
    auth = verifier = None
    if resource_url:
        auth = AuthSettings(issuer_url=issuer, resource_server_url=resource_url,
                            required_scopes=[REQUIRED_SCOPE],
                            validate_token_resource=True)
        verifier = JwtVerifier(issuer=issuer, audience=resource_url,
                               public_key_pem=public_key_pem)
    server = MCPServer('anchor-orders', version='1.0.0', auth=auth,
                       token_verifier=verifier,
                       instructions='Read-only order status for one Anchor tenant.')
    server.tool(title='Look up order status', annotations=ToolAnnotations(
        readOnlyHint=True, idempotentHint=True, openWorldHint=False))(lookup_order)
    server.resource('orders://policies/returns', title='Returns policy',
                    mime_type='text/plain')(returns_policy)
    server.prompt(title='Investigate an order')(investigate_order)
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--transport', choices=['stdio', 'http'], default='stdio')
    parser.add_argument('--port', type=int, default=4100)
    args = parser.parse_args()
    if args.transport == 'stdio':
        # stdout carries protocol messages only; diagnostics go to stderr.
        print('anchor-orders: serving on stdio', file=sys.stderr)
        build_server().run('stdio')
        return
    import uvicorn
    resource_url = f'http://127.0.0.1:{args.port}/mcp'
    server = build_server(resource_url=resource_url,
                          issuer=os.environ['ANCHOR_MCP_ISSUER'],
                          public_key_pem=os.environ['ANCHOR_MCP_ISSUER_KEY'])
    app = server.streamable_http_app(json_response=True, host='127.0.0.1')
    uvicorn.run(app, host='127.0.0.1', port=args.port, log_level='warning')


if __name__ == '__main__':
    main()

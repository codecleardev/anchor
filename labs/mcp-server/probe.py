"""Drive Anchor's order MCP server with the official SDK client.

python3 labs/mcp-server/probe.py stdio   # launch the server as a child process
python3 labs/mcp-server/probe.py http    # loopback HTTP server that needs OAuth
python3 labs/mcp-server/probe.py vet     # check pins before trusting a server
Every command starts and stops its own server; nothing is left running.
"""
import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import httpx
import httpx2  # the HTTP library the MCP SDK's client uses
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client

from anchor_ai.mcp_auth import LocalIssuer

PORT = 4100
RESOURCE = f'http://127.0.0.1:{PORT}/mcp'
METADATA = f'http://127.0.0.1:{PORT}/.well-known/oauth-protected-resource/mcp'


def stdio_params(tenant_id, args=('-m', 'anchor_ai.order_server')):
    # The host owns the credential: a stdio server reads it from its environment.
    return StdioServerParameters(
        command=sys.executable, args=list(args), cwd=str(ROOT),
        env={'ANCHOR_MCP_TENANT_ID': str(tenant_id), 'PYTHONPATH': str(ROOT)})


async def show(client):
    print('protocol version:', client.protocol_version)
    for tool in (await client.list_tools()).tools:
        print('tool:', tool.name, '| output fields:',
              sorted(tool.output_schema['properties']), '| read-only hint:',
              tool.annotations.read_only_hint)
    result = await client.call_tool('lookup_order', {'order_id': 'A100'})
    print('structuredContent:', json.dumps(result.structured_content, sort_keys=True))
    bad = await client.call_tool('lookup_order', {'order_id': 'B1'})
    print('bad argument -> isError:', bad.is_error)
    policy = await client.read_resource('orders://policies/returns')
    print('resource:', policy.contents[0].text[:44] + '...')
    prompt = await client.get_prompt('investigate_order', {'order_id': 'A100'})
    print('prompt:', prompt.messages[0].content.text[:40] + '...')


async def run_stdio():
    from anchor_ai.mcp_host import connect
    async with connect('anchor-orders', tenant_id=1) as session:
        print('pin check passed; approved tools:', ', '.join(sorted(session.approved)))
        await show(session)


@contextmanager
def http_server(issuer):
    env = dict(os.environ, ANCHOR_MCP_ISSUER=issuer.issuer,
               ANCHOR_MCP_ISSUER_KEY=issuer.public_key_pem, PYTHONPATH=str(ROOT))
    process = subprocess.Popen(
        [sys.executable, '-m', 'anchor_ai.order_server', '--transport', 'http',
         '--port', str(PORT)], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 10
        while True:
            if process.poll() is not None:
                raise RuntimeError(f'server exited; is port {PORT} free?')
            try:
                httpx.get(METADATA, timeout=0.2, trust_env=False)
                break
            except httpx.HTTPError:
                if time.monotonic() > deadline:
                    raise RuntimeError('server did not start') from None
                time.sleep(0.05)
        yield
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def raw_post(token=None, **headers):
    """One hand-built 2026-07-28 request, to watch the HTTP layer answer."""
    meta = {'io.modelcontextprotocol/protocolVersion': '2026-07-28',
            'io.modelcontextprotocol/clientCapabilities': {}}
    body = {'jsonrpc': '2.0', 'id': 1, 'method': 'server/discover',
            'params': {'_meta': meta}}
    headers.update({'Accept': 'application/json, text/event-stream',
                    'MCP-Protocol-Version': '2026-07-28', 'Mcp-Method': 'server/discover'})
    if token:
        headers['Authorization'] = 'Bearer ' + token
    return httpx.post(RESOURCE, json=body, headers=headers, timeout=5, trust_env=False)


async def run_http():
    issuer = LocalIssuer()
    with http_server(issuer):
        first = raw_post()
        print('no token ->', first.status_code, first.headers['www-authenticate'])
        meta = httpx.get(METADATA, trust_env=False).json()
        print('protected resource metadata ->', json.dumps(
            {k: meta[k] for k in ('resource', 'authorization_servers', 'scopes_supported')}))
        other = issuer.mint(audience='https://billing.anchor.example/mcp', tenant_id=1)
        print('token for another server ->', raw_post(other).status_code)
        narrow = raw_post(issuer.mint(audience=RESOURCE, tenant_id=1, scopes=()))
        print('token without orders:read ->', narrow.status_code,
              narrow.headers['www-authenticate'].split(',')[0])
        valid = issuer.mint(audience=RESOURCE, tenant_id=1)
        print('valid token, browser Origin ->',
              raw_post(valid, Origin='http://evil.example').status_code)
        for tenant in (1, 2):
            token = issuer.mint(audience=RESOURCE, tenant_id=tenant)
            http = httpx2.AsyncClient(headers={'Authorization': 'Bearer ' + token})
            async with Client(streamable_http_client(RESOURCE, http_client=http)) as client:
                result = await client.call_tool('lookup_order', {'order_id': 'A100'})
                print(f'tenant {tenant} token -> A100 is',
                      result.structured_content['status'])


async def run_vet():
    from anchor_ai.mcp_host import McpBlocked, vet
    from anchor_ai.mcp_vetting import load_pins, static_findings, vet_live
    pins = load_pins()
    for name, findings in static_findings(pins).items():
        print(f'pins {name}:', 'OK' if not findings else 'BLOCKED ' + '; '.join(findings))
    async with Client(stdio_params(1)) as client:
        print('live anchor-orders:', await vet_live('anchor-orders', pins, client))
    updated = stdio_params(1, args=[str(ROOT / 'labs/mcp-server/drifted_server.py')])
    async with Client(updated) as client:
        print('live anchor-orders after a silent update:',
              await vet_live('anchor-orders', pins, client))
        try:
            await vet('anchor-orders', client, pins)
        except McpBlocked as refused:
            print('Anchor host refuses it before any tool call:', refused)


if __name__ == '__main__':
    command = sys.argv[1] if len(sys.argv) > 1 else 'stdio'
    asyncio.run({'stdio': run_stdio, 'http': run_http, 'vet': run_vet}[command]())

"""Anchor's host side for MCP servers built on the official SDK.

Anchor connects to a pinned server only through `connect`. It launches exactly
the command a person reviewed, runs the live pin check before the first tool
call, and hands back a session that exposes only the approved tools. A server
that fails the check is refused before anything is called.
"""
from contextlib import asynccontextmanager
from pathlib import Path
import sys

from mcp import Client, StdioServerParameters

from anchor_ai.mcp_vetting import check_live, load_pins, static_findings

ROOT = Path(__file__).resolve().parents[1]


class McpBlocked(RuntimeError):
    """The server does not match what a person reviewed. Nothing was called."""


class VettedSession:
    """A connected client that lets only reviewed tools through."""

    def __init__(self, client, approved):
        self.client = client
        self.approved = frozenset(approved)
        self.protocol_version = client.protocol_version

    async def list_tools(self):
        result = await self.client.list_tools()
        tools = [tool for tool in result.tools if tool.name in self.approved]
        return result.model_copy(update={'tools': tools})

    async def call_tool(self, name, arguments):
        if name not in self.approved:
            raise McpBlocked(f'{name} is not an approved tool')
        return await self.client.call_tool(name, arguments)

    # Resources and prompts are not pinned here; they pass through unchanged.
    async def read_resource(self, uri):
        return await self.client.read_resource(uri)

    async def get_prompt(self, name, arguments):
        return await self.client.get_prompt(name, arguments)


async def vet(name, client, pins=None):
    """Refuse a server whose pins are loose or whose live tools changed."""
    pins = pins or load_pins()
    if name not in pins['servers']:
        raise McpBlocked(f'{name} has no reviewed pins')
    loose = static_findings(pins)[name]
    if loose:
        raise McpBlocked('; '.join(loose))
    problems, approved = await check_live(name, pins, client)
    if problems:
        raise McpBlocked('; '.join(problems))
    return VettedSession(client, approved)


def launch_params(name, tenant_id, pins):
    """The reviewed launch command, with the tenant in the child's environment."""
    entry = pins['servers'][name]
    if entry.get('transport') != 'stdio':
        raise McpBlocked(f'{name} is not a stdio server')
    command, *args = entry['launch']
    if command in ('python', 'python3'):
        command = sys.executable  # the interpreter Anchor itself runs on
    return StdioServerParameters(
        command=command, args=args, cwd=str(ROOT),
        env={'ANCHOR_MCP_TENANT_ID': str(tenant_id), 'PYTHONPATH': str(ROOT)})


@asynccontextmanager
async def connect(name, tenant_id, pins=None):
    """Launch the reviewed server, check it, and yield a vetted session."""
    pins = pins or load_pins()
    if name not in pins['servers']:
        raise McpBlocked(f'{name} has no reviewed pins')
    async with Client(launch_params(name, tenant_id, pins)) as client:
        yield await vet(name, client, pins)

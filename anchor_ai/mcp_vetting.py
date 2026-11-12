"""Trust an MCP server only as it was reviewed: exact version, exact tools.

config/mcp_pins.yml records what a person reviewed. The static check refuses
loose pins. The live check refuses a server whose tool definitions changed
since the review, because descriptions and schemas reach the model as text it
may follow.
"""
import hashlib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXACT_VERSION = re.compile(r'^[0-9]+\.[0-9]+\.[0-9]+$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')
REVIEWED_FIELDS = ('name', 'title', 'description', 'inputSchema', 'outputSchema',
                   'annotations')


def load_pins(path=None):
    return yaml.safe_load(Path(path or ROOT / 'config/mcp_pins.yml').read_text())


def fingerprint(tool):
    """SHA-256 of everything about a tool that the model or the host relies on."""
    data = tool.model_dump(by_alias=True, exclude_none=True, mode='json')
    reviewed = {key: data[key] for key in REVIEWED_FIELDS if key in data}
    return hashlib.sha256(json.dumps(reviewed, sort_keys=True).encode()).hexdigest()


def static_findings(pins):
    """Problems visible in the pin file alone, before anything is launched."""
    report = {}
    for name, entry in pins['servers'].items():
        findings = []
        if not entry.get('reviewed_by'):
            findings.append('no named reviewer')
        if not entry.get('tools'):
            findings.append('no reviewed tool fingerprints')
        if entry.get('owner') == 'third-party':
            package = entry.get('package') or {}
            if not EXACT_VERSION.match(str(package.get('version', ''))):
                findings.append(f"version {package.get('version')!r} is not one exact release")
            if not SHA256.match(str(package.get('sha256', ''))):
                findings.append('no sha256 for the package file')
            if not entry.get('registry_name'):
                findings.append('no verified registry name')
        report[name] = findings
    return report


async def check_live(name, pins, client):
    """Compare a connected server with its pins. Returns (problems, approved tools)."""
    entry = pins['servers'][name]
    if client.protocol_version not in entry['protocol_versions']:
        return [f'protocol {client.protocol_version} was not reviewed'], []
    live = {tool.name: fingerprint(tool) for tool in (await client.list_tools()).tools}
    pinned = entry.get('tools') or {}
    problems = [f'{tool} changed since review' for tool in sorted(pinned)
                if tool in live and live[tool] != pinned[tool]]
    problems += [f'{tool} is missing' for tool in sorted(set(pinned) - set(live))]
    problems += [f'{tool} was never reviewed' for tool in sorted(set(live) - set(pinned))]
    return problems, ([] if problems else sorted(pinned))


async def vet_live(name, pins, client):
    """The same check as one line of text, for the probe and for people."""
    problems, approved = await check_live(name, pins, client)
    if problems:
        return 'BLOCKED: ' + '; '.join(problems)
    return 'OK, approved tools: ' + ', '.join(approved)

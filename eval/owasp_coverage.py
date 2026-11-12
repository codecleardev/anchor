"""Check ops/security/owasp_map.yml: every OWASP risk listed once, honest status, real evidence."""
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = [f'LLM{n:02d}:2026' for n in range(1, 11)] + [f'ASI{n:02d}' for n in range(1, 11)]
STATUSES = {'tested_locally', 'partial', 'gap'}


def problems(root=ROOT, data=None):
    data = data if data is not None else yaml.safe_load((Path(root) / 'ops/security/owasp_map.yml').read_text())
    rows = data.get('risks') or []
    ids = [row.get('id') for row in rows]
    found = []
    for missing in sorted(set(EXPECTED) - set(ids)):
        found.append(f'{missing}: missing')
    for extra in sorted(set(ids) - set(EXPECTED)):
        found.append(f'{extra}: not in either 2026 list')
    for rid, n in Counter(ids).items():
        if n > 1:
            found.append(f'{rid}: listed {n} times')
    for row in rows:
        rid = row.get('id')
        if row.get('status') not in STATUSES:
            found.append(f"{rid}: status {row.get('status')!r} is not one of {sorted(STATUSES)}")
        if not str(row.get('residual') or '').strip():
            found.append(f'{rid}: no residual risk written down')
        evidence = row.get('evidence') or []
        if row.get('status') != 'gap' and not evidence:
            found.append(f'{rid}: claims a control with no evidence')
        for path in evidence:
            if not (Path(root) / path).exists():
                found.append(f'{rid}: evidence {path} does not exist')
    return found, rows


def main():
    found, rows = problems()
    counts = Counter(row.get('status') for row in rows)
    for row in rows:
        print(f"{row.get('id'):<11} {row.get('status'):<15} {row.get('name')}")
    print('Status counts: ' + ', '.join(f'{k}={counts[k]}' for k in sorted(STATUSES)))
    for problem in found:
        print('PROBLEM ' + problem)
    print(f"OWASP map: {'FAIL' if found else 'PASS'}, {len(rows)} risks, {len(found)} problem(s)")
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())

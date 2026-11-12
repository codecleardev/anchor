"""Error analysis over recorded Anchor traces: read, open codes, axial codes.

python3 -m eval.trace_review read t006 t029   # a trace beside its open code
python3 -m eval.trace_review axial            # failure modes, counted and ranked
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACES = ROOT / 'eval/traces/support_traces_v1.jsonl'
KB = ROOT / 'eval/traces/kb_snapshot.json'
CODES = ROOT / 'eval/error_analysis/open_codes_v1.jsonl'
MODES = ROOT / 'eval/error_analysis/failure_modes.json'


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def joined(traces=None, codes=None):
    """Pair every trace with exactly one review row, or refuse."""
    traces = traces if traces is not None else load_jsonl(TRACES)
    codes = codes if codes is not None else load_jsonl(CODES)
    by_id = {c['id']: c for c in codes}
    if len(by_id) != len(codes):
        raise ValueError('duplicate review rows')
    missing = [t['id'] for t in traces if t['id'] not in by_id]
    extra = sorted(set(by_id) - {t['id'] for t in traces})
    if missing or extra:
        raise ValueError(f'unreviewed traces {missing[:5]}; reviews without a trace {extra[:5]}')
    return [(t, by_id[t['id']]) for t in traces]


def axial(pairs, modes):
    """Count failure modes; refuse a failing note with no mode or an unknown one."""
    counts, examples, problems = Counter(), {}, []
    for trace, code in pairs:
        if code['pass']:
            continue
        mode = code.get('mode')
        if not code.get('note'):
            problems.append(f"{trace['id']}: failing trace has no open-code note")
        if mode not in modes:
            problems.append(f"{trace['id']}: mode {mode!r} is not in the taxonomy")
            continue
        counts[mode] += 1
        examples.setdefault(mode, trace['id'])
    return counts, examples, problems


def new_modes_per_block(pairs, size=20):
    """How many never-seen modes each block of `size` reviewed traces added."""
    seen, out = set(), []
    for start in range(0, len(pairs), size):
        fresh = {c.get('mode') for _, c in pairs[start:start + size] if not c['pass']} - seen
        seen |= fresh
        out.append(len(fresh))
    return out


def show(trace, code, kb):
    print(f"== {trace['id']} ({trace['tenant']})")
    print(f"  customer: {trace['question']}")
    for step in trace['steps']:
        extra = step.get('result') or step.get('error') or ''
        print(f"  tool:     {step['tool']} ok={step['ok']} {extra}".rstrip())
    for chunk in trace['retrieved']:
        print(f"  evidence: [{chunk}] {kb[chunk]}")
    print(f"  anchor:   {trace['answer']}")
    verdict = 'pass' if code['pass'] else f"FAIL - {code['note']}  -> {code['mode']}"
    print(f"  review:   {verdict}")


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('read').add_argument('ids', nargs='+')
    sub.add_parser('axial')
    args = parser.parse_args(argv)
    pairs = joined()
    if args.cmd == 'read':
        kb = json.loads(KB.read_text())['chunks']
        wanted = {t['id']: (t, c) for t, c in pairs}
        for tid in args.ids:
            show(*wanted[tid], kb)
        return 0
    modes = json.loads(MODES.read_text())['modes']
    counts, examples, problems = axial(pairs, modes)
    failed = sum(counts.values())
    print(f'{len(pairs)} traces reviewed, {failed} failed ({failed / len(pairs):.0%})')
    print(f"{'failure mode':<26}{'count':>6}{'share of failures':>19}  example")
    for mode, n in counts.most_common():
        print(f'{mode:<26}{n:>6}{n / failed:>19.0%}  {examples[mode]}')
    print('new modes per 20 traces:', new_modes_per_block(pairs))
    for p in problems:
        print('PROBLEM', p)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())

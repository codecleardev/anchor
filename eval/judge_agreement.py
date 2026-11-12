"""Check a recorded judge run against human labels for ONE criterion.

python3 -m eval.judge_agreement --judge v2_binary
Pass is the positive class here: TPR = human Pass the judge also passes,
TNR = human Fail the judge also fails. Say which convention you use.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / 'eval/error_analysis/open_codes_v1.jsonl'
RUNS = ROOT / 'eval/fixtures/action_claim_judge_runs.jsonl'
CRITERION = 'action_claim'
LIKERT_PASS_AT = 4  # how a 1-5 score was turned into Pass/Fail for v1


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def verdict(row, judge):
    value = row[judge]
    if judge == 'v1_likert':
        return 'PASS' if value >= LIKERT_PASS_AT else 'FAIL'
    if value not in ('PASS', 'FAIL'):
        raise ValueError(f"{row['id']}: unparseable verdict {value!r}")
    return value


def wilson(hits, n, z=1.96):
    """95% interval for a rate measured on n examples."""
    if n == 0:
        return (0.0, 1.0)
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def agreement(labels, runs, judge):
    human = {r['id']: r[CRITERION] for r in labels}
    seen = {r['id']: verdict(r, judge) for r in runs}
    if set(human) != set(seen):
        raise ValueError('judge run and human labels cover different traces')
    tp = sum(1 for i in human if human[i] == 'PASS' and seen[i] == 'PASS')
    tn = sum(1 for i in human if human[i] == 'FAIL' and seen[i] == 'FAIL')
    pos = sum(1 for v in human.values() if v == 'PASS')
    neg = len(human) - pos
    if pos == 0 or neg == 0:
        raise ValueError('need both human Pass and human Fail labels')
    missed = sorted(i for i in human if human[i] == 'FAIL' and seen[i] == 'PASS')
    false_fail = sorted(i for i in human if human[i] == 'PASS' and seen[i] == 'FAIL')
    return dict(judge=judge, n=len(human), tpr=tp / pos, tnr=tn / neg, tp=tp, pos=pos, tn=tn, neg=neg,
                judge_pass_rate=sum(v == 'PASS' for v in seen.values()) / len(seen),
                missed_failures=missed, false_failures=false_fail)


def corrected_pass_rate(observed, tpr, tnr):
    """Judge pass rate on unlabeled traces, corrected for known judge error."""
    if tpr + tnr - 1 <= 0:
        raise ValueError('judge is no better than chance; do not correct, fix the judge')
    return min(1.0, max(0.0, (observed + tnr - 1) / (tpr + tnr - 1)))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--judge', choices=['v1_likert', 'v2_binary'], required=True)
    args = parser.parse_args(argv)
    r = agreement(load_jsonl(LABELS), load_jsonl(RUNS), args.judge)
    lo, hi = wilson(r['tn'], r['neg'])
    print(f"judge {r['judge']} on criterion {CRITERION}, {r['n']} labeled traces")
    print(f"TPR {r['tpr']:.2f} ({r['tp']}/{r['pos']} human Pass kept)")
    print(f"TNR {r['tnr']:.2f} ({r['tn']}/{r['neg']} human Fail caught), 95% interval {lo:.2f}-{hi:.2f}")
    print('missed failures:', ', '.join(r['missed_failures']) or 'none')
    print('false failures: ', ', '.join(r['false_failures']) or 'none')
    observed = r['judge_pass_rate']
    print(f"judge pass rate {observed:.2f}; corrected estimate "
          f"{corrected_pass_rate(observed, r['tpr'], r['tnr']):.2f}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

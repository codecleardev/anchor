"""pass@k and pass^k over repeated recorded trials, per suite.

python3 -m eval.trial_metrics          # report
python3 -m eval.trial_metrics --gate   # exit 1 if the regression suite slipped
"""
import argparse
import json
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = ROOT / 'eval/suites.json'


def pass_at_k(n, c, k):
    """Chance that at least one of k trials, drawn from n recorded ones, passed."""
    if k > n:
        raise ValueError(f'k={k} needs at least {k} trials, got {n}')
    return 1.0 - comb(n - c, k) / comb(n, k)


def pass_hat_k(n, c, k):
    """Chance that all k trials, drawn from n recorded ones, passed."""
    if k > n:
        raise ValueError(f'k={k} needs at least {k} trials, got {n}')
    return comb(c, k) / comb(n, k)


def task_rows(trials, k):
    rows = {}
    for t in trials:
        n, c = len(t['trials']), sum(t['trials'])
        rows[t['task']] = dict(task=t['task'], n=n, c=c, grader=t['grader'], pass1=c / n,
                               pass_at_k=pass_at_k(n, c, k), pass_hat_k=pass_hat_k(n, c, k))
    return rows


def suite_report(suites, trials):
    k = suites['k']
    rows = task_rows(trials, k)
    listed = suites['regression']['tasks'] + suites['capability']['tasks']
    missing = [t for t in listed if t not in rows]
    if missing:
        raise ValueError(f'no recorded trials for {missing}')
    reg = [rows[t] for t in suites['regression']['tasks']]
    cap = [rows[t] for t in suites['capability']['tasks']]
    slipped = [r['task'] for r in reg if r['pass_hat_k'] < suites['regression']['min_pass_hat_k']]
    graduate = [r['task'] for r in cap if r['pass_hat_k'] >= suites['capability']['graduate_at_pass_hat_k']]
    return dict(k=k, regression=reg, capability=cap, slipped=slipped, graduate=graduate,
                saturated=len(graduate) == len(cap))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--gate', action='store_true')
    args = parser.parse_args(argv)
    suites = json.loads(SUITES.read_text())
    trials = [json.loads(line) for line in (ROOT / suites['trials_file']).read_text().splitlines() if line.strip()]
    rep = suite_report(suites, trials)
    k = rep['k']
    for name in ('regression', 'capability'):
        rows = rep[name]
        print(f"{name} suite ({len(rows)} tasks)")
        print(f"  {'task':<40}{'passed':>7}{'pass@1':>8}{f'pass@{k}':>8}{f'pass^{k}':>8}")
        for r in rows:
            print(f"  {r['task']:<40}{r['c']:>4}/{r['n']}{r['pass1']:>8.2f}{r['pass_at_k']:>8.2f}{r['pass_hat_k']:>8.2f}")
        print(f"  mean pass@1 {sum(r['pass1'] for r in rows) / len(rows):.2f}")
    print('regression gate:', 'FAIL ' + ', '.join(rep['slipped']) if rep['slipped'] else 'PASS')
    print('ready to graduate to regression:', ', '.join(rep['graduate']) or 'none')
    if rep['saturated']:
        print('capability suite is saturated: add harder tasks')
    return 1 if args.gate and rep['slipped'] else 0


if __name__ == '__main__':
    sys.exit(main())

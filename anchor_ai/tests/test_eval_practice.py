import json

import pytest

from eval import judge_agreement, trace_review, trial_metrics


def test_every_recorded_trace_has_exactly_one_review():
    pairs = trace_review.joined()
    assert len(pairs) == 100
    with pytest.raises(ValueError):
        trace_review.joined(traces=[{'id': 't999'}], codes=[])


def test_axial_coding_refuses_unknown_or_missing_modes():
    modes = json.loads(trace_review.MODES.read_text())['modes']
    pairs = [({'id': 'x1'}, {'id': 'x1', 'pass': False, 'note': 'odd', 'mode': 'vibes'}),
             ({'id': 'x2'}, {'id': 'x2', 'pass': False, 'mode': 'missing_citation'})]
    counts, _, problems = trace_review.axial(pairs, modes)
    assert counts == {'missing_citation': 1}
    assert any('vibes' in p for p in problems) and any('no open-code note' in p for p in problems)


def test_shipped_review_ranks_modes_and_saturates():
    modes = json.loads(trace_review.MODES.read_text())['modes']
    pairs = trace_review.joined()
    counts, _, problems = trace_review.axial(pairs, modes)
    assert not problems
    assert counts.most_common(1)[0] == ('unsupported_action_claim', 13)
    assert trace_review.new_modes_per_block(pairs)[-2:] == [0, 0]


def test_tpr_tnr_use_pass_as_positive_class():
    labels = [{'id': 'a', 'action_claim': 'PASS'}, {'id': 'b', 'action_claim': 'PASS'},
              {'id': 'c', 'action_claim': 'FAIL'}, {'id': 'd', 'action_claim': 'FAIL'}]
    runs = [{'id': 'a', 'v2_binary': 'PASS'}, {'id': 'b', 'v2_binary': 'FAIL'},
            {'id': 'c', 'v2_binary': 'FAIL'}, {'id': 'd', 'v2_binary': 'PASS'}]
    r = judge_agreement.agreement(labels, runs, 'v2_binary')
    assert (r['tpr'], r['tnr']) == (0.5, 0.5)
    assert r['missed_failures'] == ['d'] and r['false_failures'] == ['b']


def test_judge_run_must_cover_the_labels_and_parse():
    labels = [{'id': 'a', 'action_claim': 'PASS'}, {'id': 'b', 'action_claim': 'FAIL'}]
    with pytest.raises(ValueError):
        judge_agreement.agreement(labels, [{'id': 'a', 'v2_binary': 'PASS'}], 'v2_binary')
    with pytest.raises(ValueError):
        judge_agreement.agreement(labels, [{'id': 'a', 'v2_binary': 'PASS'}, {'id': 'b', 'v2_binary': 'maybe'}], 'v2_binary')


def test_binary_judge_beats_likert_on_the_shipped_labels():
    labels = judge_agreement.load_jsonl(judge_agreement.LABELS)
    runs = judge_agreement.load_jsonl(judge_agreement.RUNS)
    v1 = judge_agreement.agreement(labels, runs, 'v1_likert')
    v2 = judge_agreement.agreement(labels, runs, 'v2_binary')
    assert v2['tnr'] > v1['tnr'] and v2['tpr'] > v1['tpr']


def test_corrected_rate_recovers_truth_and_refuses_a_chance_judge():
    assert judge_agreement.corrected_pass_rate(0.85, 1.0, 1.0) == pytest.approx(0.85)
    with pytest.raises(ValueError):
        judge_agreement.corrected_pass_rate(0.5, 0.5, 0.5)


def test_pass_at_k_and_pass_hat_k_known_values():
    assert trial_metrics.pass_at_k(5, 3, 3) == 1.0
    assert trial_metrics.pass_hat_k(5, 3, 3) == pytest.approx(0.1)
    assert trial_metrics.pass_at_k(5, 3, 1) == trial_metrics.pass_hat_k(5, 3, 1) == pytest.approx(0.6)
    with pytest.raises(ValueError):
        trial_metrics.pass_hat_k(2, 2, 3)


def test_regression_gate_blocks_one_flaky_task():
    suites = json.loads(trial_metrics.SUITES.read_text())
    trials = [{'task': t, 'grader': 'g', 'trials': [1, 1, 1, 1, 1]}
              for t in suites['regression']['tasks'] + suites['capability']['tasks']]
    assert trial_metrics.suite_report(suites, trials)['slipped'] == []
    trials[0]['trials'] = [1, 1, 0, 1, 1]
    rep = trial_metrics.suite_report(suites, trials)
    assert rep['slipped'] == [suites['regression']['tasks'][0]]
    assert rep['saturated']

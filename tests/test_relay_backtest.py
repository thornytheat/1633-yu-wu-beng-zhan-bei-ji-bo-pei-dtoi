from copy import deepcopy
from dataclasses import replace
from itertools import product
from random import Random

import pytest

from rainrelay.relay_backtest.contracts import Paired
from rainrelay.relay_backtest.evaluation import (
    apply_calibration,
    auc_bounds,
    censored_order,
    evaluate,
    paired_auc,
    percentile,
)
from rainrelay.relay_backtest.service import (
    RANK_FLOOR,
    backcheck,
    paired,
    ranking_verdict,
    score_card,
    split,
)
from rainrelay.engine import plan
from rainrelay.hydraulic_signals.service import encode, learn_bank
from rainrelay.pump_subspace.service import fit
from rainrelay.settings import DEFAULT_DAY, TARGET
from rainrelay.station_snapshots.service import known_labels, stage


def check_packet(packet):
    book = stage(packet, DEFAULT_DAY)
    boundary = split(DEFAULT_DAY)
    historical = stage(packet, boundary.train_before - 1)
    bank = learn_bank(historical.observations, boundary.train_before)
    signals = [encode(row, bank) for row in book.observations]
    history = [encode(row, bank) for row in historical.observations]
    model = fit(history, known_labels(historical, boundary.train_before - 1))
    return backcheck(signals, book, boundary, model)


def holdout_cases(packet):
    boundary = split(DEFAULT_DAY)
    return {
        row["case_id"]
        for row in packet["observations"]
        if boundary.calibrate_before <= row["day"] < boundary.validate_before
    }


def test_holdout_separates_ordered_periods(learning):
    # TRAP-43
    intake, fold, _, signals, _, model = learning
    calibration = paired(
        signals,
        intake,
        fold.train_before,
        fold.calibrate_before,
        fold.calibrate_before - 1,
        model,
    )
    replay = paired(
        signals,
        intake,
        fold.calibrate_before,
        fold.validate_before,
        fold.snapshot - 1,
        model,
    )
    groups = [
        set(model.training_cases),
        {r.case_id for r in calibration},
        {r.case_id for r in replay},
    ]
    assert all(groups) and not any(
        a & b for idx, a in enumerate(groups) for b in groups[idx + 1 :]
    )
    assert len(replay) > 32


def test_paired_summary_and_group_totals_agree(learning):
    intake, fold, _, signals, _, model = learning
    report = backcheck(signals, intake, fold, model).report
    assert (
        sum(bucket["support"] for bucket in report["groups"].values())
        == report["holdout_cases"]
    )
    assert report["overall"]["support"] == report["holdout_cases"]
    assert report["calibration_cases"] >= 16
    assert (
        report["label_cutoffs"][0]
        < report["label_cutoffs"][1]
        < report["label_cutoffs"][2]
    )


def test_auc_treats_equal_estimates_as_half_credit():
    rows = [Paired("a", "g", 0, 0.5, 0.8, True), Paired("b", "g", 1, 0.5, 0.3, True)]
    assert paired_auc(rows) == 0.5
    assert paired_auc(rows, baseline=True) == 0.0
    assert paired_auc(rows[:1]) is None


def test_censor_before_observed_event_is_not_comparable():
    rows = [
        Paired("A", "g", 8, 4, 5, True),
        Paired("B", "g", 5, 8, 6, False),
        Paired("C", "g", 11, 8, 5, False),
    ]
    assert censored_order(rows) == 1.0
    assert censored_order(rows, baseline=True) == 0.5
    assert censored_order(rows[:2]) is None


def test_coverage_requires_actual_observation():
    with_censor = [Paired("A", "g", 9, 9, 4, True), Paired("B", "g", 20, 0, 6, False)]
    assert evaluate(with_censor, 1)["interval_coverage"] == 1
    no_data = evaluate([], 1)
    assert no_data["loss"] is None and no_data["observed_support"] == 0


def test_score_intervals_match_calibration_kind(learning):
    intake, fold, _, signals, _, model = learning
    check = backcheck(signals, intake, fold, model)
    forecast = score_card(model, check, signals[-1])
    if TARGET in {"binary", "anomaly"}:
        assert forecast.lower is None and 0 <= forecast.estimate <= 1
        assert apply_calibration(0.44, ()) == 0.44
    else:
        assert 0 <= forecast.lower <= forecast.estimate <= forecast.upper


def test_replay_thin_is_explicit(learning):
    intake, fold, _, signals, _, model = learning
    check = backcheck(signals[:7], intake, fold, model)
    assert not check.test_passed
    assert check.report["overall"]["loss"] is None
    assert percentile([], 0.8) is None


def test_auc_bounds_match_brute_force():
    rng = Random(7)
    pool = [0.1, 0.2, 0.2, 0.5, 0.9, 0.35]
    for _ in range(300):
        rows = [
            Paired(f"p{i}", "g", 1, rng.choice(pool), 0.0, True)
            for i in range(rng.randint(0, 4))
        ] + [
            Paired(f"n{i}", "g", 0, rng.choice(pool), 0.0, True)
            for i in range(rng.randint(0, 4))
        ]
        pending = [rng.choice(pool) for _ in range(rng.randint(0, 6))]
        low, high = auc_bounds(rows, pending)
        outcomes = []
        for bits in product((0, 1), repeat=len(pending)):
            assigned = rows + [
                Paired(f"u{i}", "g", bit, score, 0.0, True)
                for i, (bit, score) in enumerate(zip(bits, pending))
            ]
            value = paired_auc(assigned)
            if value is not None:
                outcomes.append(value)
        if not outcomes:
            assert low is None and high is None
        else:
            assert low == pytest.approx(min(outcomes))
            assert high == pytest.approx(max(outcomes))


def test_auc_bounds_collapse_without_pending():
    rows = [Paired("a", "g", 0, 0.5, 0.8, True), Paired("b", "g", 1, 0.5, 0.3, True)]
    assert auc_bounds(rows, []) == (0.5, 0.5)
    assert auc_bounds(rows[:1], []) == (None, None)
    assert auc_bounds([], []) == (None, None)


def test_ranking_verdict_only_settles_when_invariant():
    assert ranking_verdict(None, None) == "failed"
    assert ranking_verdict(0.5, 0.6) == "passed"
    assert ranking_verdict(0.3, 0.47) == "failed"
    assert ranking_verdict(0.3, 0.6) == "pending"
    assert ranking_verdict(RANK_FLOOR, RANK_FLOOR) == "passed"
    assert ranking_verdict(0.3, RANK_FLOOR) == "pending"


def test_unclosed_orders_can_leave_replay_pending(packet):
    cases = holdout_cases(packet)
    normals = sorted(
        {
            row["case_id"]
            for row in packet["outcomes"]
            if row["value"] == 0 and row["case_id"] in cases
        }
    )
    dropped = set(normals[::2])
    packet["outcomes"] = [
        row for row in packet["outcomes"] if row["case_id"] not in dropped
    ]
    check = check_packet(packet)
    ranking = check.report["ranking"]
    assert ranking["status"] == "pending" and not check.test_passed
    assert ranking["pending_cases"] == len(dropped)
    assert ranking["auc_low"] < ranking["threshold"] <= ranking["auc_high"]


def test_unclosed_order_that_cannot_sway_still_passes(packet):
    cases = holdout_cases(packet)
    victim = sorted(
        {
            row["case_id"]
            for row in packet["outcomes"]
            if row["value"] == 0 and row["case_id"] in cases
        }
    )[5]
    packet["outcomes"] = [
        row for row in packet["outcomes"] if row["case_id"] != victim
    ]
    check = check_packet(packet)
    ranking = check.report["ranking"]
    assert ranking["pending_cases"] == 1
    assert ranking["status"] == "passed" and check.test_passed
    assert ranking["auc_low"] >= ranking["threshold"]


def test_unrecoverable_ranking_fails(packet):
    cases = holdout_cases(packet)
    for row in packet["outcomes"]:
        if row["case_id"] in cases:
            row["value"] = 1.0 - row["value"]
    check = check_packet(packet)
    assert check.report["ranking"]["status"] == "failed"
    assert not check.test_passed


def test_conflicting_top_revision_exits_ranking(packet):
    boundary = split(DEFAULT_DAY)
    victim = next(
        row
        for row in packet["observations"]
        if boundary.calibrate_before <= row["day"] < boundary.validate_before
    )
    before = check_packet(packet)
    fork_a = deepcopy(victim)
    fork_a["revision"] += 1
    fork_a["measurements"]["kw"] += 1
    fork_b = deepcopy(victim)
    fork_b["revision"] += 1
    fork_b["measurements"]["kw"] -= 1
    # 乱序重送旧修订也不能顶上：整单退出排序，不计入未结案。
    packet["observations"] += [fork_a, fork_b]
    after = check_packet(packet)
    assert after.report["holdout_cases"] == before.report["holdout_cases"] - 1
    assert after.report["ranking"]["pending_cases"] == 0
    assert after.report["ranking"]["status"] == "passed"


def test_late_revision_does_not_change_replay(packet):
    boundary = split(DEFAULT_DAY)
    victim = next(
        row
        for row in packet["observations"]
        if boundary.calibrate_before <= row["day"] < boundary.validate_before
    )
    before = check_packet(packet)
    late = deepcopy(victim)
    late["revision"] += 3
    late["arrived"] = victim["day"] + 5
    late["measurements"]["kw"] += 1
    packet["observations"].append(late)
    assert check_packet(packet).report == before.report


def test_pending_replay_falls_back_to_manual_review(packet):
    cases = holdout_cases(packet)
    normals = sorted(
        {
            row["case_id"]
            for row in packet["outcomes"]
            if row["value"] == 0 and row["case_id"] in cases
        }
    )
    dropped = set(normals[::2])
    packet["outcomes"] = [
        row for row in packet["outcomes"] if row["case_id"] not in dropped
    ]
    result = plan(packet)
    assert result.body["evaluation_status"] == "pending"
    assert not result.body["evaluation_passed"]
    assert result.body["decisions"]
    for row in result.body["decisions"]:
        assert row["source"] == "incumbent"
        evidence = result.body["row_evidence"][row["case_id"]]
        assert "BACKTEST_GATE" in evidence["trust_reasons"]

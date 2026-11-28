from collections import defaultdict
from dataclasses import replace

from ..station_snapshots.service import known_labels
from ..pump_subspace.service import score
from ..settings import METRIC_LABEL, TARGET
from .contracts import Assessment, Folds, Paired, ScoreCard
from .evaluation import apply_calibration, auc_bounds, calibrate, evaluate, percentile

RANK_FLOOR = 0.48


def split(as_of):
    return Folds(as_of - 63, as_of - 34, as_of - 11, as_of)


def paired(signals, intake, after, before, reference_day, model):
    labels = known_labels(intake, reference_day)
    return [
        Paired(
            item.record.case_id,
            item.record.group,
            labels[item.record.case_id].value,
            score(model, item),
            score(model, item, baseline=True),
            labels[item.record.case_id].occurred,
        )
        for item in signals
        if after <= item.record.day < before
        and item.record.arrived <= reference_day
        and item.record.case_id in labels
    ]


def unresolved(signals, intake, after, before, reference_day, model):
    # 回放窗内已入账、但回执在参照日前未结案的单据：只取分数，不假定标签。
    labels = known_labels(intake, reference_day)
    return [
        Paired(
            item.record.case_id,
            item.record.group,
            -1.0,
            score(model, item),
            score(model, item, baseline=True),
            False,
        )
        for item in signals
        if after <= item.record.day < before
        and item.record.arrived <= reference_day
        and item.record.case_id not in labels
    ]


def ranking_verdict(low, high):
    # 未结案单无论怎样判成报警或正常，达标结论都不变时才能给定论。
    if low is None or high is None:
        return "failed"
    if low >= RANK_FLOOR:
        return "passed"
    if high < RANK_FLOOR:
        return "failed"
    return "pending"


def backcheck(signals, intake, bounds, model):
    calibration = paired(
        signals,
        intake,
        bounds.train_before,
        bounds.calibrate_before,
        bounds.calibrate_before - 1,
        model,
    )
    holdout = paired(
        signals,
        intake,
        bounds.calibrate_before,
        bounds.validate_before,
        bounds.snapshot - 1,
        model,
    )
    pending = unresolved(
        signals,
        intake,
        bounds.calibrate_before,
        bounds.validate_before,
        bounds.snapshot - 1,
        model,
    )
    steps = calibrate(calibration, model.incumbent)
    evidence = [
        replace(row, predicted=apply_calibration(row.predicted, steps))
        for row in holdout
    ]
    radius = (
        None
        if TARGET in {"binary", "anomaly"} or len(calibration) < 16
        else percentile(
            [abs(row.actual - row.predicted) for row in calibration if row.occurred],
            0.80,
        )
    )
    overall = evaluate(evidence, radius)
    loss, benchmark = overall["loss"], overall["reference_loss"]
    if TARGET == "anomaly":
        rank = overall["auc"]
        low, high = auc_bounds(
            evidence,
            [
                apply_calibration(row.predicted, steps)
                for row in pending
            ],
        )
        verdict = ranking_verdict(low, high)
        passed = verdict == "passed"
    else:
        rank = None
        low = high = None
        passed = (
            loss is not None
            and benchmark is not None
            and loss <= 1.25 * benchmark + 0.02
        )
        verdict = "passed" if passed else "failed"
    grouped = defaultdict(list)
    for row in evidence:
        grouped[row.group].append(row)
    pending_groups = defaultdict(int)
    for row in pending:
        pending_groups[row.group] += 1
    report = {
        "metric": METRIC_LABEL,
        "overall": overall,
        "groups": {k: evaluate(rows, radius) for k, rows in sorted(grouped.items())},
        "ranking": {
            "status": verdict,
            "threshold": RANK_FLOOR if TARGET == "anomaly" else None,
            "auc": rank,
            "auc_low": low,
            "auc_high": high,
            "pending_cases": len(pending),
            "pending_groups": dict(sorted(pending_groups.items())),
        },
        "calibration_cases": len(calibration),
        "holdout_cases": len(holdout),
        "holdout_days": [bounds.calibrate_before, bounds.validate_before - 1],
        "label_cutoffs": [
            bounds.train_before - 1,
            bounds.calibrate_before - 1,
            bounds.snapshot - 1,
        ],
        "fold_start": [
            bounds.train_before,
            bounds.calibrate_before,
            bounds.validate_before,
        ],
        "calibration_points": len(steps),
        "interval_radius": radius,
    }
    gate = (
        passed
        and model.state is not None
        and len(calibration) >= 16
        and overall["observed_support"] >= 16
    )
    return Assessment(steps, radius, gate, verdict, report)


def score_card(model, assessment, signal):
    estimate = apply_calibration(score(model, signal), assessment.calibration)
    prior = score(model, signal, baseline=True)
    lower = (
        max(0.0, estimate - assessment.radius)
        if assessment.radius is not None
        else None
    )
    upper = estimate + assessment.radius if assessment.radius is not None else None
    return ScoreCard(signal, estimate, prior, lower, upper)

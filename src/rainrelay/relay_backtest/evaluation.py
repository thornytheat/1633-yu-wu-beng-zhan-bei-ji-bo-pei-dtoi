from bisect import bisect_left
from collections import Counter
from itertools import groupby
from math import ceil, log
from statistics import mean

from ..settings import TARGET


def percentile(values, coverage):
    ordered = sorted(values)
    if not ordered:
        return None
    rank = min(len(ordered), max(1, ceil((len(ordered) + 1) * coverage)))
    return ordered[rank - 1]


def primary_loss(actual, predicted):
    return (actual - predicted) ** 2


def calibrate(records, prior):
    if (
        TARGET != "binary"
        or len(records) < 32
        or len({row.actual for row in records}) < 2
    ):
        return ()
    # 合并相邻反序概率区间，先按原始打分聚合再给局部基率小样本收缩。
    pools = []
    for prob, group in groupby(
        sorted(records, key=lambda row: row.predicted), key=lambda row: row.predicted
    ):
        entries = list(group)
        shrink = 0.65
        pools.append(
            [
                prob,
                sum(row.actual for row in entries) + shrink * prior,
                len(entries) + shrink,
            ]
        )
        while (
            len(pools) > 1 and pools[-2][1] * pools[-1][2] > pools[-1][1] * pools[-2][2]
        ):
            edge, yes, weight = pools.pop()
            lower = pools[-1]
            lower[:] = [edge, lower[1] + yes, lower[2] + weight]
    return tuple(
        (edge, min(0.995, max(0.005, yes / weight))) for edge, yes, weight in pools
    )


def apply_calibration(prediction, steps):
    if not steps:
        return prediction
    index = bisect_left([edge for edge, _ in steps], prediction)
    return steps[min(index, len(steps) - 1)][1]


def reliability(records, *, baseline=False):
    levels = [[0, 0.0, 0.0] for _ in range(5)]
    for row in records:
        prob = row.incumbent if baseline else row.predicted
        count = levels[min(4, max(0, int(prob * 5)))]
        count[0] += 1
        count[1] += prob
        count[2] += row.actual
    return [
        {
            "from": i / 5,
            "until": (i + 1) / 5,
            "count": count,
            "mean_score": estimate / count if count else None,
            "event_rate": hits / count if count else None,
        }
        for i, (count, estimate, hits) in enumerate(levels)
    ]


def paired_auc(rows, *, baseline=False):
    if not rows:
        return None
    prior_neg = 0
    gain = 0.0
    positives = sum(row.actual == 1 for row in rows)
    negatives = len(rows) - positives
    if not positives or not negatives:
        return None
    key = (lambda row: row.incumbent) if baseline else (lambda row: row.predicted)
    for _, tied in groupby(sorted(rows, key=key), key=key):
        rows_at_score = tuple(tied)
        pos = sum(row.actual == 1 for row in rows_at_score)
        neg = len(rows_at_score) - pos
        gain += pos * (prior_neg + neg / 2)
        prior_neg += neg
    return gain / (positives * negatives)


def _concord(high, low):
    return 1.0 if high > low else 0.5 if high == low else 0.0


def auc_bounds(rows, pending):
    """未结案单任意判成报警或正常时，排序指标（AUC）的可达区间。

    已结案单的标签固定，未结案单只知其分数。固定未结案单中判报警的
    笔数 a 后，分子关于“哪些笔判报警”在分数最高的 a 笔处取最大、
    最低的 a 笔处取最小（交换论证：把较高分单从正常改判报警，分子
    不减）；分母只与 a 有关。逐 a 取极值即得精确区间，无需枚举
    2^k 种判定。任一端无可行判定（分母为零）时返回 (None, None)。
    """
    positives = [row.predicted for row in rows if row.actual == 1]
    negatives = [row.predicted for row in rows if row.actual != 1]
    base = sum(_concord(p, n) for p in positives for n in negatives)
    gains = [sum(_concord(s, n) for n in negatives) for s in pending]
    costs = [sum(_concord(p, s) for p in positives) for s in pending]
    total_pos, total_neg, k = len(positives), len(negatives), len(pending)

    def extreme(reverse):
        # 前 a 笔判报警：reverse=True 时高分优先（上界），否则低分优先（下界）。
        order = sorted(zip(pending, gains, costs), key=lambda item: item[0], reverse=reverse)
        tally = Counter(item[0] for item in order)
        seen = Counter()
        equal_pairs = 0.0
        alarm_gain = 0.0
        normal_cost = sum(item[2] for item in order)
        best = None
        for a in range(k + 1):
            if a:
                score, gain, cost = order[a - 1]
                alarm_gain += gain
                normal_cost -= cost
                equal_pairs += tally[score] - 2 * seen[score] - 1
                seen[score] += 1
            pairs = (total_pos + a) * (total_neg + k - a)
            if not pairs:
                continue
            span = a * (k - a)
            cross = span - 0.5 * equal_pairs if reverse else 0.5 * equal_pairs
            value = (base + alarm_gain + normal_cost + cross) / pairs
            if best is None or (reverse and value > best) or (not reverse and value < best):
                best = value
        return best

    return extreme(False), extreme(True)


def censored_order(rows, *, baseline=False):
    pairs = 0
    correct = 0.0
    for ended in rows:
        if not ended.occurred:
            continue
        p = ended.incumbent if baseline else ended.predicted
        for later in rows:
            if later.actual <= ended.actual:
                continue
            other = later.incumbent if baseline else later.predicted
            pairs += 1
            correct += 1 if p < other else 0.5 if p == other else 0
    return correct / pairs if pairs else None


def evaluate(rows, radius):
    observed = [row for row in rows if row.occurred]
    actual = [row.actual for row in observed]
    losses = [primary_loss(row.actual, row.predicted) for row in observed]
    control = [primary_loss(row.actual, row.incumbent) for row in observed]
    result = {
        "support": len(rows),
        "observed_support": len(observed),
        "loss": mean(losses) if losses else None,
        "reference_loss": mean(control) if control else None,
        "average_actual": mean(actual) if actual else None,
        "mean_bias": mean(row.predicted - row.actual for row in observed)
        if observed
        else None,
    }
    if TARGET in {"binary", "anomaly"}:
        result.update(
            auc=paired_auc(observed),
            reference_auc=paired_auc(observed, baseline=True),
            reliability=reliability(observed),
        )
    elif TARGET == "censored":
        result.update(
            concordance=censored_order(rows),
            reference_concordance=censored_order(rows, baseline=True),
            censored=len(rows) - len(observed),
        )
    if radius is not None and observed:
        result["interval_coverage"] = sum(
            abs(row.actual - row.predicted) <= radius for row in observed
        ) / len(observed)
    return result

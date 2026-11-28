from collections import defaultdict
from math import isfinite

REVIEW_NAME = "备机相容与送达时限"
IMPACT_NAME = "液压容量代理量"
HEADROOM_NAME = "运输剩余分钟"
OVERRIDE_NOTE = "当前运输时窗不足以完成高扬程复核"


def operational_check(readings, estimate):
    """考虑高扬程与雨季响应要求，只保留有兼容备机和送达窗口的候选。"""
    inflow = readings["inflow"]
    kw = readings["kw"]
    head = readings["head"]
    rain = readings["rain"]
    transit = readings["transit"]
    impact = head * inflow / (100 * max(kw, 8))
    headroom = transit - (18 + 12 * int(inflow > 580) + rain / 8)
    override = bool(head > 17 and transit < 36 and rain > 32)
    if not isfinite(impact) or not isfinite(headroom):
        raise ValueError("业务复核的观测量超出计算范围")
    return {
        "name": REVIEW_NAME,
        "impact_label": IMPACT_NAME,
        "headroom_label": HEADROOM_NAME,
        "impact": round(impact, 6),
        "headroom": round(headroom, 6),
        "requires_operator": override,
        "reason": OVERRIDE_NOTE if override else "",
    }


def summarize_workload(actions, evidence):
    distribution = defaultdict(
        lambda: {
            "selected_impact": 0.0,
            "selected": 0,
            "tight_window": 0,
            "needs_operator": 0,
        }
    )
    for action in actions:
        branch = distribution[action.cohort]
        current = evidence[action.case_id]["operational_check"]
        if action.status == "allocated":
            branch["selected"] += 1
            branch["selected_impact"] += current["impact"]
            if current["headroom"] < 0:
                branch["tight_window"] += 1
        if current["requires_operator"]:
            branch["needs_operator"] += 1
    return {
        name: {**data, "selected_impact": round(data["selected_impact"], 4)}
        for name, data in sorted(distribution.items())
    }

from statistics import median


def _energy_index(item):
    pump = item.record.reported
    if None in (pump["inflow"], pump["head"], pump["kw"]):
        return None
    return pump["inflow"] * pump["head"] / (max(pump["kw"], 8) * 100)


def context(current, neighbors, old, score):
    hydraulic = current.record.reported
    candidate_head = hydraulic["head"]
    candidates = []
    for row in neighbors:
        local = row.record.reported
        if (
            row.record.case_id == current.record.case_id
            or local["mate"] != 1
            or local["head"] is None
        ):
            continue
        if candidate_head is not None and abs(local["head"] - candidate_head) <= 3.5:
            if local["transit"] is not None and local["transit"] >= 30:
                candidates.append(row.record.case_id)
    reference = [v for entry in old if (v := _energy_index(entry)) is not None]
    no_match = (
        not candidates and (hydraulic["rain"] or 0) > 63 and (candidate_head or 0) > 15
    )
    return {
        "decision": "雨峰期同扬程备机缺口需调度员核验" if no_match else "",
        "support": len(reference),
        "candidate_backup_ids": sorted(candidates),
        "nominal_efficiency": median(reference) if reference else None,
        "flow_energy_ratio": _energy_index(current),
        "subspace_residual": score,
    }

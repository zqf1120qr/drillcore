from .composition import details, difference


def layout(records, start, end, threshold):
    """组织区间并集。存在重叠的记录按冲突组呈现，直到用户缩小筛选范围。"""
    groups = []
    for record in records:
        low = max(start, record["depth_from"]) if start is not None else record["depth_from"]
        high = min(end, record["depth_to"]) if end is not None else record["depth_to"]
        if groups and low < groups[-1]["to"]:
            groups[-1]["to"] = max(groups[-1]["to"], high)
            groups[-1]["records"].append(record)
            groups[-1]["kind"] = "conflict"
        else:
            groups.append({"from": low, "to": high, "kind": "record", "records": [record]})
    if not groups and (start is None or end is None):
        return {"segments": [], "covered_length": 0, "missing_length": 0}
    cursor = start if start is not None else groups[0]["from"]
    segments = []
    previous = None
    covered = missing = 0

    def gap(low, high):
        return {"kind": "gap", "from": low, "to": high}

    for group in groups:
        if cursor < group["from"]:
            segments.append(gap(cursor, group["from"]))
            missing += group["from"] - cursor
            previous = None
        covered += group["to"] - group["from"]
        current = group["records"][0] if group["kind"] == "record" else None
        if previous and current and previous["depth_to"] == current["depth_from"]:
            reason = None
            if previous["analysis_version"] != current["analysis_version"]:
                reason = "不同解译版本的统计口径尚未核验"
            elif previous["depth_reference"] != current["depth_reference"]:
                reason = "深度参考基准不同"
            distance, reason = (None, reason) if reason else difference(previous, current)
            changes = []
            if distance is not None:
                changes = sorted(
                    (item for item in details(previous, current) if item["delta"] != 0),
                    key=lambda item: -abs(item["delta"]),
                )[:3]
            group["transition"] = {"from_analysis_id": previous["analysis_id"], "difference": distance,
                                   "notable": distance is not None and distance >= threshold,
                                   "reason": reason, "changes": changes}
        segments.append(group)
        previous = current
        cursor = group["to"]
    if end is not None and cursor < end:
        segments.append(gap(cursor, end))
        missing += end - cursor
    return {"segments": segments, "covered_length": covered, "missing_length": missing}


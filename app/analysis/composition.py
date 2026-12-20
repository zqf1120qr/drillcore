def difference(first, second):
    """用标准矿物 ID 对齐组成，保留零检出并单独处理缺失值。"""
    x, y = first["composition"], second["composition"]
    if not x or not y or not first["core_pixels"] or not second["core_pixels"]:
        return None, "缺少有效统计"
    if x.keys() != y.keys():
        return None, "目标矿物集合不同"
    totals = [sum(entry["area_pct"] for entry in values.values()) for values in (x, y)]
    if min(totals) <= 0:
        return None, "无有效非零矿物组成"
    return sum(abs(x[key]["area_pct"] - y[key]["area_pct"]) for key in x) / sum(totals), None


def details(first, second):
    x, y = first["composition"], second["composition"]
    rows = []
    for key in sorted(x.keys() | y.keys()):
        before = x[key]["area_pct"] if key in x else None
        after = y[key]["area_pct"] if key in y else None
        rows.append({"mineral_id": key, "name": (x.get(key) or y[key])["name"], "before": before,
                     "after": after, "delta": after - before if before is not None and after is not None else None})
    return rows


def compare(records):
    names = {key: entry["name"] for record in records for key, entry in record["composition"].items()}
    return {"records": records, "minerals": [
        {"mineral_id": key, "name": names[key],
         "values": [record["composition"].get(key, {}).get("area_pct") for record in records]}
        for key in sorted(names)
    ]}


def similar(reference, candidates, limit):
    ranked = []
    for candidate in candidates:
        distance, reason = difference(reference, candidate)
        ranked.append({
            "record": candidate, "similarity": None if distance is None else 1 - distance, "reason": reason,
            "different_version": reference["analysis_version"] != candidate["analysis_version"],
        })
    ranked.sort(key=lambda item: (
        item["similarity"] is None, -(item["similarity"] or 0), item["record"]["analysis_id"],
    ))
    comparable = sum(item["similarity"] is not None for item in ranked)
    return {"reference": reference, "candidate_count": len(ranked), "comparable_count": comparable,
            "incomparable_count": len(ranked) - comparable, "items": ranked[:limit]}


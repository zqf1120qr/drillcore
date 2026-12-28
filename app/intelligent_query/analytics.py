from collections import defaultdict
from itertools import combinations
from statistics import mean

from app.analysis.composition import difference
from app.analysis.longitudinal import layout
from .fields import ANALYSIS_CAPABILITIES
from .schemas import Operator as Op


def composition(record):
    values = defaultdict(float)
    for row in record.attributes["minerals"]:
        values[row["mineral_id"]] += float(row["area_pct"])
    return dict(values)


def analysis_composition(record):
    return {**record.attributes, "composition": {
        row["mineral_id"]: {"mineral_id": row["mineral_id"], "name": row["mineral_name"],
                            "area_pct": float(row["area_pct"]), "pixel_count": row["pixel_count"]}
        for row in record.attributes["minerals"]
    }}


def pair_gaps(records):
    """每条记录只与同检测集合的有效记录计算距离，每个无序对计算一次。"""
    cohorts = defaultdict(list)
    for record in records:
        item = analysis_composition(record)
        if item["core_pixels"] and item["composition"] and sum(
                value["area_pct"] for value in item["composition"].values()) > 0:
            cohorts[frozenset(item["composition"])].append(item)
    metrics = {}
    for cohort in cohorts.values():
        if len(cohort) < 3:
            continue
        distances = defaultdict(list)
        for first, second in combinations(cohort, 2):
            distance, _ = difference(first, second)
            if distance is not None:
                distances[str(first["analysis_id"])].append(distance)
                distances[str(second["analysis_id"])].append(distance)
        for key, values in distances.items():
            if len(values) >= 2:
                metrics[key] = {"value": mean(values), "peer_count": len(values), "cohort_size": len(cohort),
                                "detail": f"与同检测集合的 {len(values)} 条岩心比较"}
    return metrics


def rare_values(records):
    tested, detected = defaultdict(int), defaultdict(int)
    stats = {}
    for record in records:
        if not record.attributes["core_pixels"]:
            continue
        rows = record.attributes["minerals"]
        stats[record.record_id] = rows
        for row in rows:
            key = row["mineral_id"]
            tested[key] += 1
            detected[key] += int(row["pixel_count"] > 0)
    metrics = {}
    for record_id, rows in stats.items():
        values = [(detected[row["mineral_id"]] / tested[row["mineral_id"]], row)
                  for row in rows if row["pixel_count"] > 0 and tested[row["mineral_id"]] >= 2
                  and detected[row["mineral_id"]] < tested[row["mineral_id"]]]
        if values:
            frequency = min(value for value, _ in values)
            minerals = [{"mineral_id": row["mineral_id"], "name": row["mineral_name"],
                         "detected": detected[row["mineral_id"]], "tested": tested[row["mineral_id"]]}
                        for value, row in values if value == frequency]
            detail = "、".join(f"{row['name']}（{row['detected']}/{row['tested']} 条检出）" for row in minerals)
            metrics[record_id] = {"value": frequency, "minerals": minerals, "detail": detail}
    return metrics


def diversity_values(records):
    return {record.record_id: {"value": sum(row["pixel_count"] > 0 for row in record.attributes["minerals"]),
                               "detail": f"统计 {len(record.attributes['minerals'])} 种有检测记录的矿物"}
            for record in records if record.attributes["core_pixels"] and record.attributes["minerals"]}


def adjacent_values(records):
    holes = defaultdict(list)
    by_id = {}
    for record in records:
        item = analysis_composition(record)
        holes[record.borehole_id].append(item)
        by_id[item["analysis_id"]] = item
    metrics = {}
    for items in holes.values():
        items.sort(key=lambda item: (item["depth_from"], item["depth_to"], item["analysis_id"]))
        # 复用数据分析页面的缺口、重叠、版本及参考基准判定。
        for segment in layout(items, None, None, 1)["segments"]:
            transition = segment.get("transition")
            if not transition or transition["difference"] is None:
                continue
            current = segment["records"][0]
            previous = by_id[transition["from_analysis_id"]]
            metrics[str(current["analysis_id"])] = {
                "value": transition["difference"], "previous_id": str(previous["analysis_id"]),
                "previous_depth": [float(previous["depth_from"]), float(previous["depth_to"])],
                "detail": f"与前一区间 {previous['depth_from']}–{previous['depth_to']} m 比较"
                          + ("（深度基准未登记）" if current["depth_reference"] is None else ""),
            }
    return metrics


INSUFFICIENT = {
    Op.OUTLIER: "在当前范围内，找不到至少三条矿物检测项目一致且具有有效组成的岩心，无法区分相对独特程度。",
    Op.TYPICAL: "在当前范围内，找不到至少三条矿物检测项目一致且具有有效组成的岩心，无法计算有意义的相对代表性。",
    Op.RARE: "当前范围内没有至少两条有效检测记录且检出频率低于100%的矿物，暂时不能区分低频检出情况。",
    Op.DIVERSITY: "当前范围内没有可用的主判矿物分类统计，无法比较检出矿物种类数。",
    Op.ADJACENT: "当前范围内没有可比较的同孔同版本、记录深度相接区间；扫描缺口、重叠及不同统计条件的记录不能作为相邻变化计算。",
}


def measure(records, operator, cache=None):
    cache = {} if cache is None else cache
    if operator in (Op.OUTLIER, Op.TYPICAL):
        if "pair_gaps" not in cache:
            cache["pair_gaps"] = pair_gaps(records)
        values = cache["pair_gaps"]
    elif operator == Op.RARE:
        values = rare_values(records)
    elif operator == Op.DIVERSITY:
        values = diversity_values(records)
    else:
        values = adjacent_values(records)
    capability = ANALYSIS_CAPABILITIES[operator]
    all_values = [item["value"] for item in values.values()]
    metrics = {}
    for key, item in values.items():
        # 相对排名用于现有软条件融合，原始指标保留给用户；合法零值不排除。
        rank = sum(value <= item["value"] if capability.higher_first else value >= item["value"]
                   for value in all_values) / len(all_values)
        metrics[key] = {**item, "score": rank, "operator": operator.value, "label": capability.metric,
                        "unit": capability.unit}
    summary = {"operator": operator.value, "name": capability.name, "candidate_count": len(records),
               "eligible_count": len(metrics), "limitation": capability.limitation,
               "metric": capability.metric, "unit": capability.unit}
    if operator in (Op.OUTLIER, Op.TYPICAL) and values:
        summary["peer_range"] = [min(item["peer_count"] for item in values.values()),
                                 max(item["peer_count"] for item in values.values())]
    if not metrics:
        summary["reason"] = INSUFFICIENT[operator]
    return metrics, summary

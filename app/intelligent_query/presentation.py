from copy import deepcopy
import re

from sqlalchemy import or_, select
from app.data_management.models import Mineral
from .fields import FIELDS
from .schemas import Operator
from .sources import aggregate_minerals


def public_text(text, records):
    """仅处理展示文字，表格、链接和会话中的标识保持原值。"""
    from .tools import TOOLS

    labels = {r["global_id"]: f"{r['borehole_name']} {r['attributes']['box_code']} 箱" for r in records}
    text = re.sub(r"(?:ID|记录编号|记录ID)?\s*[:：=]?\s*(local:analysis:\d+)",
                  lambda match: labels.get(match[1].lower(), "该岩心"), text, flags=re.I)
    text = re.sub(r"(?<![a-zA-Z])(?:record_id|analysis_id|global_id|ID)\s*[:：=#]?\s*\d+", "该岩心", text, flags=re.I)
    terms = {key: spec.meaning for key, spec in FIELDS.items()}
    terms.update({name: "查询" for name in TOOLS})
    terms.update({op.value: "筛选" for op in Operator})
    terms.update({"matched_count": "匹配数", "returned_count": "返回数", "candidate_count": "候选数",
                  "ranking_preview": "排序结果", "by_borehole": "分孔统计", "borehole_statistics": "钻孔统计",
                  "mean_pct": "平均占比", "area_pct": "面积占比", "depth_m": "扫描深度",
                  "similarity_pct": "相似度", "difference_pct": "差异度", "pixel_count": "像元数"})
    terms.update({"capabilities": "查询能力", "record_id": "岩心", "global_id": "岩心",
                  "analysis_id": "岩心", "borehole_id": "钻孔", "mineral_id": "矿物"})
    return re.sub(r"(?<![a-zA-Z0-9_])[a-zA-Z]+(?:_[a-zA-Z]+)+|(?<![a-zA-Z])capabilities(?![a-zA-Z])",
                  lambda match: terms.get(match[0].lower(), ""), text, flags=re.I).replace("`", "").strip()


def present(response, session):
    """展示维度按矿物实体组织；查询匹配依据仍保留每个独立条件。"""
    result = deepcopy(response)
    records = [row["record"] for row in result.get("results", [])] + result.get("related_records", [])
    if result.get("answer"):
        result["answer"] = public_text(result["answer"], records)
    columns = {}
    analysis_columns = {}
    saved_names = {column["id"]: column["name"] for column in result.get("mineral_columns", [])}
    targets = {match.get("target") for row in result.get("results", []) for match in row.get("matches", [])
               if match["field"] == "mineral_area_pct"}
    ids = [value for value in targets if type(value) is int and value not in saved_names]
    names = [value for value in targets if isinstance(value, str)]
    mineral_names = dict(saved_names)
    if ids or names:
        query = select(Mineral.mineral_id, Mineral.mineral_name).where(
            or_(Mineral.mineral_id.in_(ids), Mineral.mineral_name.in_(names)))
        mineral_names.update(session.execute(query).all())
    ids_by_name = {name: key for key, name in mineral_names.items()}
    fields = set()
    show_composition = False
    seen = set()
    rows = []
    for row in result.get("results", []):
        record = row["record"]
        if record["global_id"] in seen:
            continue
        seen.add(record["global_id"])
        rows.append(row)
        stats = aggregate_minerals(record["attributes"]["minerals"])
        for stat in stats:
            # JSON 历史快照及新响应使用相同的精度和表示形式。
            stat["area_pct"] = str(stat["area_pct"])
        record["attributes"]["minerals"] = stats
        by_id = {stat["mineral_id"]: stat for stat in stats}
        for match in row.get("matches", []):
            fields.add(match["field"])
            if match["op"] == "composition_similar":
                show_composition = True
            if match["field"] != "mineral_area_pct":
                continue
            target = match.get("target")
            if isinstance(target, str):
                target = ids_by_name.get(target, target)
            stat = by_id.get(target)
            columns.setdefault(target, {"id": target, "name": saved_names.get(target) or
                                       (stat["mineral_name"] if stat else mineral_names.get(target) or str(target))})
        row["mineral_values"] = {str(key): str(stat["area_pct"]) for key, stat in by_id.items()}
        row["metrics"] = {}
        for metric in row.get("analysis_metrics", []):
            row["metrics"][metric["operator"]] = metric
            analysis_columns.setdefault(metric["operator"], {"id": metric["operator"], "label": metric["label"],
                                                              "unit": metric["unit"]})
    result["results"] = rows
    result["mineral_columns"] = list(columns.values())
    result["analysis_columns"] = list(analysis_columns.values())
    result["show_mineral_count"] = "mineral_count" in fields and "composition_diversity" not in analysis_columns
    result["show_composition"] = show_composition
    result["show_mineral_summary"] = not fields or bool(fields & {"description", "composition"})
    return result

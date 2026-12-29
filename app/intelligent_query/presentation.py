from copy import deepcopy
from sqlalchemy import or_, select
from app.data_management.models import Mineral
from .sources import aggregate_minerals


def present(response, session):
    """展示维度按矿物实体组织；查询匹配依据仍保留每个独立条件。"""
    result = deepcopy(response)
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
    return result

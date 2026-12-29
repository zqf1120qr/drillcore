import json
from collections import defaultdict
from statistics import mean
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, ValidationError
from sqlalchemy import select

from app.analysis import api as analysis_api
from app.analysis.composition import difference
from app.data_management import repository
from . import config
from .analytics import analysis_composition
from .executor import AnalysisUnavailable, candidate_data, execute, leaves
from .fields import AREA_BASIS, DEPTH_BASIS, ANALYSIS_CAPABILITIES, FIELDS
from .knowledge import retrieve
from .llm import ModelUnavailable
from .models import FuzzyRule
from .schemas import Contract, Condition, ConditionGroup, Operator as Op, QueryIR, Sort, CandidateScope, EntityValue
from .sources import EntityError, LocalSource, MAX_ENTITY_RESULTS, UnsupportedQuery
from .state import apply_query, condition_edit, resolve_reference, visible_refs


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


class EntityLookup(Contract):
    entity_type: Literal["mineral", "borehole"]
    query: str = Field(min_length=1, max_length=128)
    source_scope: str = Field(default="local", min_length=1, max_length=128, description="默认 local，钻孔可指定业务来源")
    limit: int = Field(default=10, ge=1, le=MAX_ENTITY_RESULTS)


class Search(Contract):
    operation: Literal["NEW", "ADD", "MODIFY"] = "NEW"
    conditions: ConditionGroup = Field(default_factory=lambda: ConditionGroup(logic="AND", items=[]))
    candidate_scope: CandidateScope = "all"
    sort: list[Sort] = Field(default_factory=list, max_length=10)
    limit: int | None = Field(default=None, ge=1, le=1000)
    within_previous: bool = False
    replace_soft: bool = False


class Record(Contract):
    reference: str | int


class CoreDetail(Record):
    mineral: EntityValue | None = None


class Borehole(Contract):
    borehole: EntityValue | None = None
    record: str | int | None = None


class ResultScope(Contract):
    scope: Literal["current", "returned", "displayed"] = "current"
    references: list[str] = Field(default_factory=list, max_length=1000)


class Scope(ResultScope):
    mineral: EntityValue | None = None
    scope: Literal["current", "returned", "displayed", "all"] = "current"


class Comparison(Contract):
    references: list[str] = Field(min_length=2, max_length=8)
    mineral_targets: list[EntityValue] = Field(default_factory=list, max_length=12)


class Similarity(Record):
    scope: Literal["all", "same", "borehole"] = "all"
    borehole: EntityValue | None = None
    depth_from: float | None = None
    depth_to: float | None = None
    limit: int = Field(default=20, ge=1, le=100)


class Longitudinal(Borehole):
    depth_from: float | None = None
    depth_to: float | None = None
    version: str | None = None


class Region(Record):
    shape: Literal["rectangle", "polygon"]
    points: list[tuple[float, float]] = Field(min_length=2, max_length=256)


class Knowledge(Contract):
    query: str = Field(min_length=1, max_length=1000)
    types: list[Literal["domain_term", "knowledge_document", "query_capability"]] = Field(
        default_factory=lambda: ["domain_term", "knowledge_document"], min_length=1)
    limit: int = Field(default=4, ge=1, le=8)


class Control(Contract):
    operation: Literal["REMOVE", "SELECT", "RESET", "UNDO"]
    target: str | None = None


# 工具名、说明与参数契约来自同一注册表。
TOOLS = {
    "search_cores": (Search, "检索岩心。conditions 为逻辑组，默认按匹配度排序。NEW 新查询/ADD 追加条件/MODIFY 修改指定条件；within_previous=true 限定上次全部匹配；MODIFY+replace_soft=true 替换旧软分析角度。组成分析也用此工具。"),
    "read_core": (CoreDetail, "读取一条岩心的属性及矿物统计。只查某种矿物时传 mineral。reference 使用 @序号、local:analysis:ID 或 selected。"),
    "read_borehole": (Borehole, "查询钻孔属性及关联记录。传 borehole(孔名、孔号或 ID) 或 record(岩心引用)。钻孔表缺少地区和坐标。"),
    "lookup_entities": (EntityLookup, "按名称、别名或编号检索矿物或钻孔候选。候选需确认，不能直接当作已匹配实体。"),
    "capabilities": (Contract, "查看字段、可用算子和数据源能力。"),
    "result_details": (ResultScope, "读取最近查询的排序、匹配指标和分析依据，可指定引用或范围。"),
    "summarize": (Scope, "统计岩心及矿物。传 mineral 时按钻孔统计该矿物平均面积占比。all=全库，current=全部匹配，returned=查询返回，displayed=可见行，references=指定引用。"),
    "compare_cores": (Comparison, "比较2至8条岩心组成，返回各矿物真实占比及每对 Bray-Curtis 差异率；references 用记录 ID 或上表的 @序号；可明确 mineral_targets 作为对比表重点矿物。"),
    "similar_cores": (Similarity, "复用组成相似分析，在指定候选范围内查找与参考岩心相似的其他岩心，可指定钻孔与深度。"),
    "longitudinal": (Longitudinal, "查某孔的真实纵向扫描分布、缺口与相邻组成变化。指定 borehole 或 record。"),
    "region_statistics": (Region, "对岩心原始图像像元坐标的明确选区统计面积；必须有真实坐标。"),
    "knowledge_search": (Knowledge, "检索有来源的领域术语、知识文档或业务能力；返回原文证据。"),
    "query_control": (Control, "取消已有条件用 REMOVE，target 为字段名，depth 包括全部深度限制；矿物字段可在冒号后附具体目标。UNDO 恢复上次查询，RESET 清空条件，SELECT 选择一条记录。"),
}


def definitions():
    # 从参数契约生成简洁的工具说明，完整类型校验在执行前进行。
    return {name: {"用途": description, "参数": list(contract.model_fields),
                   "必填": [key for key, field in contract.model_fields.items() if field.is_required()]}
            for name, (contract, description) in TOOLS.items()}


def argument_schema():
    # 同一字段按算子的参数形状分组，避免把相对排序和数值比较混为一类。
    search = Search.model_json_schema()
    definitions = search.pop("$defs")
    alternatives = []
    for name, spec in FIELDS.items():
        groups = defaultdict(list)
        for op in spec.operators:
            shape = spec.argument_shape(op)
            groups[shape].append(op.value)
        for shape, operators in groups.items():
            properties = {"field": {"const": name}, "op": {"enum": operators}}
            required = ["field", "op"]
            if name == "mineral_area_pct":
                properties["target"] = {"anyOf": [{"type": "string", "minLength": 1, "maxLength": 128},
                                                   {"type": "integer"}]}
                required.append("target")
            number = {"type": "number"}
            if name == "mineral_area_pct":
                number.update(minimum=0, maximum=100)
            if shape == "interval":
                properties["value"] = {"type": "array", "items": number, "minItems": 2, "maxItems": 2}
            elif shape == "reference":
                properties["value"] = {"type": ["string", "integer"]}
            elif shape == "number":
                properties["value"] = number
            elif shape != "none":
                properties["value"] = {"type": shape}
            if shape != "none":
                required.append("value")
            else:
                properties["value"] = {"type": "null"}
            alternatives.append({"type": "object", "properties": properties, "required": required,
                                 "additionalProperties": False})
    definitions["Condition"] = {"anyOf": alternatives}
    contracts = {name: search if name == "search_cores" else contract.model_json_schema()
                 for name, (contract, _) in TOOLS.items()}
    return definitions, contracts


def ir_preview(ir):
    if ir and isinstance(ir.get("candidate_scope"), list):
        return {**ir, "candidate_scope": {"count": len(ir["candidate_scope"])}}
    return ir


def compact_record(record):
    a = record["attributes"]
    return {"id": record["global_id"], "borehole_id": record["borehole_id"], "borehole_code": record["borehole_code"],
            "borehole_name": record["borehole_name"], "box": a["box_code"], "depth_m": record["depth"],
            "depth_reference": record.get("depth_reference"), "source_scope": a.get("source_scope"),
            "version": a.get("analysis_version"), "image_size": [a.get("image_width"), a.get("image_height")],
            "unclassified_pct": round(100*a["unclassified_pixels"]/a["core_pixels"], 3) if a.get("core_pixels") else None,
            "mineral_area_pct": {m["mineral_name"]: round(float(m["area_pct"]), 3) for m in a["minerals"]},
            "detected_minerals": [m["mineral_name"] for m in a["minerals"] if m["pixel_count"] > 0]}


def compact_rows(rows, ranking=False):
    """排名预览只发送相关指标，详情工具可读取完整矿物统计。"""
    output = []
    for i, row in enumerate(rows[:config.AGENT_RESULT_ROWS], 1):
        source = row["record"]
        if ranking:
            record = {"id": source["global_id"], "borehole": source["borehole_name"],
                      "box": source["attributes"]["box_code"], "depth_m": source["depth"]}
            targets = {match.get("target") for match in row.get("matches", [])}
            record["mineral_area_pct"] = {stat["mineral_name"]: f"{float(stat['area_pct']):.3f}%"
                                          for stat in source["attributes"]["minerals"] if stat["mineral_id"] in targets}
        else:
            record = compact_record(source)
        record["ordinal"] = i
        if not ranking and row.get("matches"):
            record["matches"] = [{"field": m["field"], "target": m.get("target"), "op": m["op"],
                                  "actual_value": m.get("value"), "relative_rank_score": round(m["score"], 4)
                                  if m.get("score") is not None else None} for m in row["matches"]]
        for metric in row.get("analysis_metrics", []):
            key = metric["label"]
            value = round(metric["value"] * 100, 3) if metric["unit"] == "%" else metric["value"]
            record.setdefault("analysis_metrics", []).append({"name": key, "value": value, "unit": metric["unit"],
                                                              "detail": metric["detail"]})
        output.append(record)
    return output


class BusinessTools:
    def __init__(self, session, state):
        self.session = session
        self.source = LocalSource(session)
        self.state = state
        self.last_rows = None
        self.last_diagnostics = {}
        self.operation = "ANSWER"
        self.references = []
        self.related_records = {}
        self.chart = None

    def record(self, ref):
        record = self.source.get(resolve_reference(self.state, ref))
        if record is None:
            raise UnsupportedQuery("指定岩心不存在")
        return record

    def hole(self, args):
        if (args.record is None) == (args.borehole is None):
            raise UnsupportedQuery("请指定一个钻孔或关联岩心")
        if args.record is not None:
            return repository.get_borehole(self.session, self.record(args.record).borehole_id)
        entity = self.source.require_entity("borehole", args.borehole)
        return repository.get_borehole(self.session, entity["id"])

    def lookup_entities(self, args):
        result = self.source.lookup_entities(**args.model_dump())
        if result["status"] == "invalid":
            raise EntityError(result)
        return result

    def matched_refs(self):
        # 早期会话只记录了截断后的引用，按保存的 IR 补齐完整集合。
        returned = self.state.get("result_refs", [])
        count = self.state.get("diagnostics", {}).get("matched_count")
        if "matched_refs" not in self.state and self.state.get("ir") and (count is None or count > len(returned)):
            diagnostics = {}
            execute(self.session, QueryIR.model_validate(self.state["ir"]), diagnostics)
            self.state["matched_refs"] = diagnostics["matched_refs"]
        return self.state.get("matched_refs", returned)

    def search_cores(self, args):
        for order in args.sort:
            if "order" not in order.model_fields_set and any(
                item.field == order.field and item.op == Op.HIGH for item in leaves(args.conditions)
            ):
                order.order = "desc"
        ir = QueryIR(conditions=args.conditions, candidate_scope=args.candidate_scope, sort=args.sort,
                     **({"limit": args.limit} if args.limit is not None else {}))
        within_previous = args.within_previous
        if within_previous:
            if args.candidate_scope != "all":
                raise UnsupportedQuery("请在指定候选 ID 和上次全部匹配之间选择一种范围")
            if "result_refs" not in self.state:
                raise UnsupportedQuery("当前没有可限定的上次查询结果")
            ir.candidate_scope = self.matched_refs()
        if args.operation == "MODIFY":
            if not self.state.get("ir"):
                raise UnsupportedQuery("当前没有待修改的查询")
            prior = QueryIR.model_validate(self.state["ir"])
            def key(item):
                return item.field, self.source._mineral_id(item.target) if item.field == "mineral_area_pct" else item.target
            previous_keys = {key(item) for item in leaves(prior.conditions)}
            updates = defaultdict(list)
            for item in leaves(ir.conditions):
                updates[key(item)].append(item)
            if ir.conditions.logic == "AND" and all(isinstance(item, Condition) for item in ir.conditions.items):
                def replace(item):
                    new = updates.get(key(item), [])
                    if len(new) > 1:
                        return ConditionGroup(logic="AND", items=new)
                    return new[0] if new else None
                retained = condition_edit(prior.conditions, lambda item: key(item) in updates or
                                           (args.replace_soft and item.kind == "soft"), replace)
                added = ConditionGroup(logic="AND", items=[item for item in ir.conditions.items if key(item) not in previous_keys])
            else:
                if prior.conditions.logic != "AND" or any(isinstance(item, ConditionGroup) for item in prior.conditions.items):
                    raise UnsupportedQuery("修改嵌套逻辑组时请提供完整的新查询条件，保持原有明确限制及逻辑关系")
                retained = condition_edit(prior.conditions, lambda item: key(item) in updates or
                                           (args.replace_soft and item.kind == "soft"), lambda item: None)
                added = ir.conditions
            ir = prior.model_copy(update={"conditions": ConditionGroup(logic="AND", items=[retained, added]),
                      "candidate_scope": ir.candidate_scope if within_previous or ir.candidate_scope != "all" else prior.candidate_scope,
                      "sort": ir.sort or prior.sort, "limit": ir.limit if "limit" in ir.model_fields_set else prior.limit})
        if "limit" not in ir.model_fields_set and args.operation == "NEW":
            ir.limit = 1000
        state, rows, diagnostics = apply_query(self.session, self.state, args.operation, ir)
        self.state, self.last_rows, self.last_diagnostics = state, rows, diagnostics
        self.chart = None
        self.operation = args.operation
        conditions = list(leaves(QueryIR.model_validate(state["ir"]).conditions))
        fuzzy = []
        for item in conditions:
            if item.op in (Op.HIGH, Op.LOW, Op.NEAR, Op.RANGE):
                rule = self.session.scalar(select(FuzzyRule).where(FuzzyRule.field == item.field,
                                                                 FuzzyRule.operator == item.op))
                fuzzy.append({"field": item.field, "operator": item.op.value,
                              "parameters": rule.params if rule else {},
                              "basis": "按当前有效统计相对排序，无固定阈值" if item.op in (Op.HIGH, Op.LOW)
                              and (rule is None or rule.params.get("method") != "linear") else "按已配置模糊规则或距离计算"})
        diagnostics["fuzzy_basis"] = fuzzy
        # 比较对象数量是样本数，避免模型把它当成差异度区间。
        analyses = [{"method": ANALYSIS_CAPABILITIES[Op(item["operator"])].meaning,
                     "eligible_count": item["eligible_count"], "basis": "相对排序，无固定阈值"}
                    for item in diagnostics["analyses"]]
        evidence = {**diagnostics, "analyses": analyses, "returned_count": len(rows), "ranking_preview": compact_rows(rows[:3], ranking=True),
                "conditions": state["ir"]["conditions"],
                "scope": ir_preview(state["ir"])["candidate_scope"], "statistical_basis": AREA_BASIS,
                "ranking": state["ir"]["sort"] or "按匹配分数降序；硬条件全部满足"}
        targets = {item.target for item in conditions if item.field == "mineral_area_pct"}
        if rows and len(targets) == 1:
            evidence["borehole_statistics"] = self.summarize(Scope(mineral=targets.pop()))
        return evidence

    def read_core(self, args):
        record = self.record(args.reference)
        target = self.source._mineral_id(args.mineral) if args.mineral is not None else None
        self.related_records[record.global_id] = record.model_dump(mode="json")
        stats = [row for row in record.attributes["minerals"] if target is None or row["mineral_id"] == target]
        return {"id": record.global_id, "borehole": record.borehole_name, "borehole_code": record.borehole_code,
                "box": record.attributes["box_code"], "depth_m": record.depth, "statistical_basis": AREA_BASIS,
                "core_pixels": record.attributes["core_pixels"], "unclassified_pixels": record.attributes["unclassified_pixels"],
                "statistics": [{"name": row["mineral_name"], "area_pct": f"{float(row['area_pct']):.3f}%",
                                "pixel_count": row["pixel_count"]} for row in stats]}

    def read_borehole(self, args):
        hole = self.hole(args)
        _, _, records, _ = candidate_data(self.session, QueryIR(conditions=ConditionGroup(logic="AND", items=[
            {"field": "borehole_id", "op": "eq", "value": hole.borehole_id}])))
        return {"borehole_id": hole.borehole_id, "borehole_code": hole.borehole_code, "borehole_name": hole.borehole_name,
                "source_scope": hole.source_scope, "external_borehole_id": hole.external_borehole_id,
                "verification_status": hole.verification_status, "region": None, "location": None,
                "location_note": "钻孔表没有地区、坐标或位置字段；不能从孔名或来源推断地区。",
                "scan_range_m": [min(r.depth[0] for r in records), max(r.depth[1] for r in records)] if records else None,
                "records": [{"id": r.global_id, "box": r.attributes["box_code"], "depth_m": r.depth} for r in records[:config.AGENT_RESULT_ROWS]],
                "record_count": len(records)}

    def capabilities(self, args):
        return {**self.source.capabilities(), "region_location_supported": False}

    def scoped_records(self, args):
        if args.references:
            ids = list(dict.fromkeys(resolve_reference(self.state, ref) for ref in args.references))
            return [self.record(ref) for ref in ids]
        if args.scope == "all":
            return candidate_data(self.session, QueryIR())[2]
        if args.scope == "displayed":
            refs = visible_refs(self.state)
        elif "result_refs" not in self.state:
            raise UnsupportedQuery("此范围尚无查询结果，请指定记录或范围")
        else:
            refs = self.matched_refs() if args.scope == "current" else self.state["result_refs"]
        records = self.source.get_many([self.source._parse_id(ref) for ref in refs])
        if len(records) != len(refs):
            raise UnsupportedQuery("查询范围内的岩心记录已变化，请重新查询")
        return records

    def summarize(self, args):
        records = self.scoped_records(args)
        if args.mineral is not None:
            target = self.source._mineral_id(args.mineral)
            groups = defaultdict(list)
            for record in records:
                groups[record.borehole_id].append(record)
            holes = []
            for rows in groups.values():
                values = [float(stat["area_pct"]) for row in rows for stat in row.attributes["minerals"]
                          if stat["mineral_id"] == target]
                holes.append({"borehole": rows[0].borehole_name, "records": len(rows), "tested": len(values),
                              "mean_pct": round(mean(values), 3) if values else None})
            holes.sort(key=lambda hole: -(hole["mean_pct"] if hole["mean_pct"] is not None else -1))
            return {"mineral": args.mineral, "count": len(records), "borehole_count": len(holes), "by_borehole": holes,
                    "basis": "按各孔有统计行的岩心主判面积占比算术平均，含零值，缺失不计，单位%"}
        groups, minerals = defaultdict(list), defaultdict(list)
        for r in records:
            groups[r.borehole_code].append(r)
            for mineral in r.attributes["minerals"]:
                minerals[mineral["mineral_name"]].append((float(mineral["area_pct"]), mineral["pixel_count"] > 0))
        stats = []
        for name, values in minerals.items():
            numbers = [value for value, _ in values]
            stats.append({"name": name, "tested": len(values), "detected": sum(detected for _, detected in values),
                          "min_pct": round(min(numbers), 3), "max_pct": round(max(numbers), 3),
                          "mean_pct": round(mean(numbers), 3)})
        stats.sort(key=lambda item: (-item["detected"], -item["mean_pct"], item["name"]))
        def summary(values):
            return {"min": min(values), "max": max(values), "mean": round(mean(values), 3)} if values else None
        return {"count": len(records), "by_borehole": {code: len(rows) for code, rows in groups.items()},
                "depth_m": [min(r.depth[0] for r in records), max(r.depth[1] for r in records)] if records else None,
                "depth_from_m": summary([r.depth[0] for r in records]), "depth_to_m": summary([r.depth[1] for r in records]),
                "detected_mineral_count": summary([sum(m["pixel_count"] > 0 for m in r.attributes["minerals"])
                                                   for r in records if r.attributes["minerals"]]),
                "minerals": stats, "common_detected": [item["name"] for item in stats if item["detected"] == len(records)],
                "basis": AREA_BASIS + " 均值只对有统计行的岩心作算术平均，非加权整体面积。"}

    def result_details(self, args):
        if not self.state.get("ir") and not self.state.get("display_rows"):
            raise UnsupportedQuery("当前没有可解释的查询结果")
        use_display = args.scope == "displayed" or any(ref.startswith("@") for ref in args.references)
        rows = self.state.get("display_rows", self.state.get("results", [])) if use_display else self.state.get("results", [])
        if not use_display and args.scope == "current" and len(self.matched_refs()) > len(rows):
            # 只有需要超出查询上限的排名详情时才补算完整指标。
            ir = QueryIR.model_validate(self.state["ir"])
            rows = execute(self.session, ir.model_copy(update={"limit": len(self.matched_refs())}))
        positions = {row["record"]["global_id"]: i for i, row in enumerate(rows, 1)}
        if args.references:
            refs = {resolve_reference(self.state, ref) for ref in args.references}
            if not refs.issubset(positions):
                raise UnsupportedQuery("指定记录不在当前结果范围内")
            rows = [row for row in rows if row["record"]["global_id"] in refs]
        elif args.scope == "displayed":
            refs = set(visible_refs(self.state))
            rows = [row for row in rows if row["record"]["global_id"] in refs]
        preview = compact_rows(rows)
        for row in preview:
            row["ordinal"] = positions[row["id"]]
        ir = ir_preview(self.state.get("ir"))
        return {"ir": ir, "diagnostics": self.state.get("diagnostics", {}),
                "rows": preview, "count": len(rows), "basis": AREA_BASIS}

    def compare_cores(self, args):
        records = [self.record(ref) for ref in args.references]
        ids = [int(r.record_id) for r in records]
        comparison = analysis_api.compare(analysis_api.Compare(analysis_ids=ids), self.session)
        # 对比表直接使用业务返回值，优先展示有明显差异的矿物列。
        def spread(mineral):
            known = [v for v in mineral["values"] if v is not None]
            return max(known) - min(known) if len(known) > 1 else 0
        if args.mineral_targets:
            names = {}
            for target in args.mineral_targets:
                entity = self.source.require_entity("mineral", target)
                names[entity["id"]] = entity["name"]
            by_id = {m["mineral_id"]: m for m in comparison["minerals"]}
            minerals = [by_id.get(target, {"mineral_id": target, "name": name,
                                           "values": [None] * len(records)}) for target, name in names.items()]
        else:
            minerals = sorted(comparison["minerals"], key=spread, reverse=True)[:4]
        self.chart = {"labels": [m["name"] for m in minerals],
                      "series": [{"name": f"{r.borehole_name} · {r.attributes['box_code']} 箱",
                                  "values": [m["values"][i] for m in minerals]} for i, r in enumerate(records)]}
        if self.operation == "ANSWER":
            self.last_rows = [{"record": r.model_dump(mode="json"), "matches": [
                {"field": "mineral_area_pct", "target": m["mineral_id"], "op": "eq", "value": m["values"][i]}
                for m in minerals]} for i, r in enumerate(records)]
            self.last_diagnostics = {"matched_count": len(records)}
        pairs = []
        compositions = [analysis_composition(r) for r in records]
        for i, r in enumerate(records):
            for j in range(i+1, len(records)):
                gap, reason = difference(compositions[i], compositions[j])
                pairs.append({"first": r.global_id, "second": records[j].global_id,
                              "difference_pct": round(gap*100, 3) if gap is not None else None, "reason": reason})
        self.chart["pairs"] = pairs
        focus = []
        for mineral in minerals:
            values = mineral["values"]
            item = {**mineral, "unit": "%"}
            if len(values) == 2 and None not in values:
                item["delta_percentage_points"] = round(values[1] - values[0], 3)
            focus.append(item)
        return {"records": [{"id": r.global_id, "borehole": r.borehole_name, "box": r.attributes["box_code"],
                             "depth_m": r.depth} for r in records],
                "focus_minerals": focus, "pairs": pairs, "basis": AREA_BASIS}

    def similar_cores(self, args):
        reference = self.record(args.reference)
        hole_id = self.hole(Borehole(borehole=args.borehole)).borehole_id if args.scope == "borehole" else None
        result = analysis_api.similar(analysis_api.Similar(reference_id=int(reference.record_id), scope=args.scope,
                    borehole_id=hole_id, depth_from=args.depth_from, depth_to=args.depth_to, limit=args.limit), self.session)
        rows = []
        for item in result["items"]:
            record = self.record(str(item["record"]["analysis_id"]))
            rows.append({"record": record.model_dump(mode="json"), "matches": [{"field": "composition",
                         "op": "composition_similar", "value": reference.global_id, "target": None, "score": item["similarity"]}],
                         "score": item["similarity"], "reason": item["reason"]})
        if self.operation == "ANSWER":
            self.last_rows = rows
            self.last_diagnostics = {"matched_count": result["candidate_count"]}
        return {"reference": reference.global_id, "candidate_count": result["candidate_count"],
                "comparable_count": result["comparable_count"], "incomparable_count": result["incomparable_count"],
                "rows": [{**r, "similarity_pct": round(row["score"]*100, 3) if row["score"] is not None else None,
                          "reason": row["reason"]} for r, row in zip(compact_rows(rows), rows)]}

    def longitudinal(self, args):
        hole = self.hole(args)
        result = analysis_api.borehole_longitudinal(hole.borehole_id, analysis_api.Longitudinal(
            depth_from=args.depth_from, depth_to=args.depth_to, version=args.version), self.session)
        return {**result, "segments": [{**seg, "records": [r["analysis_id"] for r in seg.get("records", [])]}
                                       for seg in result["segments"]][:config.AGENT_RESULT_ROWS],
                "borehole": hole.borehole_code, "basis": DEPTH_BASIS}

    def region_statistics(self, args):
        result = analysis_api.region(int(self.record(args.reference).record_id), analysis_api.Region(
            shape=args.shape, points=args.points), self.session)
        return {**result, "basis": AREA_BASIS}

    def knowledge_search(self, args):
        references = retrieve(self.session, args.query, limit=args.limit, source_ids=["local"], entity_types=args.types)
        self.references.extend(ref for ref in references if ref not in self.references)
        return [{"content": ref["content"], "source": ref["metadata"], "entity_type": ref["entity_type"],
                 "entity_id": ref["entity_id"], "similarity": round(ref["similarity"], 4)}
                for ref in references]

    def query_control(self, args):
        state, rows, diagnostics = apply_query(self.session, self.state, args.operation, target=args.target)
        self.state, self.last_rows, self.last_diagnostics = state, rows, diagnostics
        self.chart = None
        self.operation = args.operation
        return {"operation": args.operation, "record_count": len(rows), "ranking_preview": compact_rows(rows, ranking=True), **diagnostics}

    def call(self, name, raw):
        if name not in TOOLS:
            return {"error": {"type": "invalid_tool", "parameter": "tool", "reason": "未知工具"}}
        try:
            args = TOOLS[name][0].model_validate(raw)
            return getattr(self, name)(args)
        except AnalysisUnavailable as exc:
            return {"unavailable": str(exc), "analysis": exc.summary}
        except EntityError as exc:
            result = exc.result
            return {"error": {"type": result["status"], "parameter": result["entity_type"],
                              "value": result["value"], "reason": result["reason"],
                              "source_scope": result["source_scope"], "candidates": result["candidates"]}}
        except ValidationError as exc:
            errors = exc.errors(include_input=False, include_url=False, include_context=False)
            first = errors[0]
            return {"error": {"type": "invalid_parameter", "parameter": list(first["loc"]),
                              "reason": first["msg"], "issues": errors[:3]}}
        except HTTPException as exc:
            if exc.status_code >= 500:
                raise ModelUnavailable("业务分析服务暂时不可用") from exc
            return {"error": {"type": "invalid_parameter", "parameter": name, "reason": str(exc.detail)}}
        except UnsupportedQuery as exc:
            return {"error": {"type": "invalid_parameter", "parameter": name, "reason": str(exc)}}

import re
from collections import defaultdict
from dataclasses import asdict
from decimal import Decimal
from typing import Protocol, Iterable

from sqlalchemy import and_, case, false, func, not_, or_, select, text, true
from sqlalchemy.orm import Session

from app.data_management import repository
from app.data_management.models import Analysis, Borehole, MineralStatistic, Mineral
from .fields import AREA_BASIS, FIELDS, ANALYSIS_CAPABILITIES
from .schemas import Condition, ConditionGroup, Operator as Op, QueryIR, RecordChange, StandardRecord


class UnsupportedQuery(ValueError):
    pass


def aggregate_minerals(rows):
    """按规范矿物 ID 汇总同一岩心的主判分类面积，保留原始统计行引用。"""
    grouped = {}
    seen = set()
    for row in rows:
        # 历史快照可能重复携带同一组统计行，按原始行引用去重。
        ids = row.get("statistics_ids", [row["statistics_id"]] if "statistics_id" in row else [])
        if ids and set(ids) <= seen:
            continue
        seen.update(ids)
        key = row["mineral_id"]
        if key not in grouped:
            grouped[key] = {
                "mineral_id": key, "mineral_name": row["mineral_name"],
                "english_name": row.get("english_name"), "area_pct": Decimal(0),
                "pixel_count": 0, "class_codes": [], "statistics_ids": [],
            }
        item = grouped[key]
        item["area_pct"] += Decimal(str(row["area_pct"]))
        item["pixel_count"] += row["pixel_count"]
        item["class_codes"].extend(row.get("class_codes", [row["class_code"]] if "class_code" in row else []))
        item["statistics_ids"].extend(ids)
    for item in grouped.values():
        if len(item["class_codes"]) == 1:
            item["class_code"] = item["class_codes"][0]
        if len(item["statistics_ids"]) == 1:
            item["statistics_id"] = item["statistics_ids"][0]
    return list(grouped.values())


def mineral_aliases(mineral):
    aliases = [mineral.english_name]
    if mineral.synonyms:
        aliases.extend(re.split(r"[,，;；、\n]", mineral.synonyms))
    return list(dict.fromkeys(alias.strip() for alias in aliases if alias.strip()))


class SourceAdapter(Protocol):
    def capabilities(self) -> dict: ...
    def get_schema(self) -> dict: ...
    def search(self, ir: QueryIR) -> list[StandardRecord]: ...
    def get(self, record_id: str) -> StandardRecord | None: ...
    def iter_changed_records(self, known_ids: Iterable[str] = ()) -> Iterable[RecordChange]: ...
    def health(self) -> dict: ...


class LocalSource:
    source_id = "local"
    columns = {
        "analysis_id": Analysis.analysis_id, "borehole_id": Analysis.borehole_id,
        "borehole_code": Borehole.borehole_code, "box_code": Analysis.box_code,
        "borehole_name": Borehole.borehole_name, "source_scope": Borehole.source_scope,
        "analysis_version": Analysis.analysis_version, "depth_reference": Analysis.depth_reference,
        "depth_from": Analysis.depth_from, "depth_to": Analysis.depth_to,
    }

    def __init__(self, session: Session):
        self.session = session

    def get_schema(self):
        return {name: asdict(field) for name, field in FIELDS.items()}

    def capabilities(self):
        return {"entity_types": ["analysis"], "fields": self.get_schema(),
                "logic": ["AND", "OR", "NOT"], "sort": [*self.columns, "mineral_area_pct", "mineral_count", "score"],
                "analysis_capabilities": {operator.value: asdict(capability)
                                          for operator, capability in ANALYSIS_CAPABILITIES.items()}}

    def health(self):
        try:
            self.session.execute(text("SELECT 1"))
            return {"source_id": self.source_id, "available": True}
        except Exception as exc:
            return {"source_id": self.source_id, "available": False, "error": type(exc).__name__}

    def _mineral_id(self, target):
        if isinstance(target, str) and target.isdecimal():
            target = int(target)
        matches = [
            mineral.mineral_id for mineral in repository.list_minerals(self.session)
            if (target == mineral.mineral_id or isinstance(target, str)
                and target.casefold() in [name.casefold() for name in
                                         [mineral.mineral_name, *mineral_aliases(mineral)]])
        ]
        if len(matches) != 1:
            raise UnsupportedQuery(f"目标矿物无法唯一识别：{target}")
        return matches[0]

    def _column(self, field, target):
        if field == "mineral_count" and target is None:
            return select(case((func.count() == 0, None), else_=func.count(
                func.distinct(MineralStatistic.mineral_id)).filter(MineralStatistic.pixel_count > 0))).where(
                MineralStatistic.analysis_id == Analysis.analysis_id,
            ).correlate(Analysis).scalar_subquery()
        if field == "mineral_area_pct":
            mineral_id = self._mineral_id(target)
            # 无统计行时 SUM 返回 NULL，NOT 也不会将未知数据判为匹配。
            return select(func.sum(MineralStatistic.area_pct)).where(
                MineralStatistic.analysis_id == Analysis.analysis_id,
                MineralStatistic.mineral_id == mineral_id,
            ).correlate(Analysis).scalar_subquery()
        if field not in self.columns or target is not None:
            raise UnsupportedQuery(f"不支持字段或目标：{field}, {target}")
        return self.columns[field]

    def _condition(self, item):
        if isinstance(item, ConditionGroup):
            children = [self._condition(child) for child in item.items]
            if item.logic == "NOT":
                return not_(children[0])
            return and_(true(), *children) if item.logic == "AND" else or_(false(), *children)
        if not isinstance(item, Condition):
            raise UnsupportedQuery("未知条件")
        field = FIELDS.get(item.field)
        if field is None or item.op not in field.executable or item.kind != "hard":
            raise UnsupportedQuery(f"本阶段不支持条件：{item.field}/{item.op}/{item.kind}")
        value = item.value
        if item.field == "depth":
            start, end = value
            if item.op == Op.OVERLAPS:
                return and_(Analysis.depth_from < end, Analysis.depth_to > start)
            return and_(Analysis.depth_from >= start, Analysis.depth_to <= end)
        column = self._column(item.field, item.target)
        return {
            Op.EXACT: column.__eq__, Op.EQ: column.__eq__, Op.GT: column.__gt__,
            Op.GTE: column.__ge__, Op.LT: column.__lt__, Op.LTE: column.__le__,
        }[item.op](value)

    def _record(self, row, stats):
        identifier = str(row["analysis_id"])
        properties = dict(row)
        properties["minerals"] = aggregate_minerals([dict(stat) for stat in stats])
        return StandardRecord(
            global_id=f"local:analysis:{identifier}", source_id=self.source_id, entity_type="analysis",
            record_id=identifier, borehole_id=row["borehole_id"], borehole_code=row["borehole_code"],
            borehole_name=row["borehole_name"], depth=(row["depth_from"], row["depth_to"]),
            depth_reference=row["depth_reference"], attributes=properties, statistical_basis=AREA_BASIS,
            detail_url=f"/boreholes/{row['borehole_id']}?analysis={identifier}",
        )

    def search(self, ir: QueryIR):
        if ir.entity_type != "analysis" or set(ir.source_scope) != {self.source_id}:
            raise UnsupportedQuery("本地适配器当前仅支持 local 的 analysis 对象")
        query = select(Analysis.analysis_id).join(Borehole).where(self._condition(ir.conditions))
        if ir.candidate_scope != "all":
            query = query.where(Analysis.analysis_id.in_([self._parse_id(key) for key in ir.candidate_scope]))
        for sort in ir.sort:
            column = self._column(sort.field, sort.target)
            order = column.asc() if sort.order == "asc" else column.desc()
            query = query.order_by(order.nulls_last())
        ids = self.session.scalars(query.order_by(Analysis.analysis_id).limit(ir.limit)).all()
        return self.get_many(ids)

    def _parse_id(self, record_id: str) -> int:
        prefix = "local:analysis:"
        value = str(record_id).removeprefix(prefix)
        if not value.isdecimal():
            raise UnsupportedQuery(f"无效的本地岩心 ID：{record_id}")
        if len(value) > 10 or int(value) > 2147483647:
            raise UnsupportedQuery("岩心 ID 超出有效范围")
        return int(value)

    def get(self, record_id):
        row = repository.get_analysis(self.session, self._parse_id(record_id))
        if row is None:
            return None
        return self._record(row, repository.list_statistics(self.session, row["analysis_id"]))

    def get_many(self, ids):
        """批量读取解译记录和矿物统计，按候选顺序返回。"""
        if not ids:
            return []
        records = repository._analysis_query().where(Analysis.analysis_id.in_(ids))
        rows = {row["analysis_id"]: row for row in self.session.execute(records).mappings()}
        query = select(*MineralStatistic.__table__.c, Mineral.mineral_name, Mineral.english_name).join(Mineral).where(
            MineralStatistic.analysis_id.in_(ids)
        ).order_by(MineralStatistic.analysis_id, MineralStatistic.class_code)
        stats = defaultdict(list)
        for row in self.session.execute(query).mappings():
            stats[row["analysis_id"]].append(row)
        return [self._record(rows[key], stats[key]) for key in ids if key in rows]

    def iter_changed_records(self, known_ids=()):
        # 业务表无修改时间，完整读取后由内容哈希识别变化。
        ids = self.session.scalars(select(Analysis.analysis_id).order_by(Analysis.analysis_id)).all()
        present = {str(key) for key in ids}
        for key in ids:
            record = self.get(str(key))
            if record is not None:
                yield RecordChange(record_id=str(key), record=record)
        for key in set(known_ids) - present:
            record = self.get(key)
            if record is None:
                yield RecordChange(record_id=key, deleted=True)
            else:
                yield RecordChange(record_id=key, record=record)

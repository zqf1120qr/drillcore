from __future__ import annotations

from enum import StrEnum
import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class Operator(StrEnum):
    EXACT = "exact_match"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"
    OVERLAPS = "overlaps"
    WITHIN = "within"
    SEMANTIC = "semantic_similar"
    HIGH = "fuzzy_high"
    LOW = "fuzzy_low"
    NEAR = "fuzzy_near"
    RANGE = "fuzzy_range"
    COMPOSITION = "composition_similar"
    OUTLIER = "composition_outlier"
    RARE = "rare_mineral"
    DIVERSITY = "composition_diversity"
    ADJACENT = "adjacent_difference"
    TYPICAL = "composition_typicality"


MAX_CANDIDATES = 10_000
CandidateScope = Literal["all"] | Annotated[list[str], Field(max_length=MAX_CANDIDATES)]
EntityValue = Annotated[str, Field(min_length=1, max_length=128)] | StrictInt
COLLECTIVE_OPERATORS = (Operator.OUTLIER, Operator.RARE, Operator.DIVERSITY, Operator.ADJACENT, Operator.TYPICAL)
VALUELESS = (Operator.HIGH, Operator.LOW, *COLLECTIVE_OPERATORS)
INTERVAL = (Operator.OVERLAPS, Operator.WITHIN, Operator.RANGE)
TEXT = (Operator.EXACT, Operator.SEMANTIC)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Condition(Contract):
    field: str = Field(min_length=1, max_length=80)
    target: EntityValue | None = None
    op: Operator
    value: Any = None
    kind: Literal["hard", "soft"] = "hard"

    @model_validator(mode="after")
    def check_value(self):
        from .fields import FIELDS

        spec = FIELDS.get(self.field)
        if spec is None or self.op not in spec.operators:
            raise ValueError(f"字段 {self.field} 不支持算子 {self.op}")
        kind = "hard" if self.op in spec.executable else "soft"
        if "kind" not in self.model_fields_set:
            self.kind = kind
        elif self.kind != kind:
            raise ValueError(f"{self.op} 需要 {kind} 条件")
        if (self.field == "mineral_area_pct") != (self.target is not None):
            raise ValueError("仅矿物面积占比条件需要指定目标矿物")
        shape = spec.argument_shape(self.op)
        if shape == "none":
            if self.value is not None:
                raise ValueError(f"{self.op} 无需条件值")
            return self

        value = self.value
        if shape in ("string", "reference"):
            if shape == "reference" and type(value) is int:
                return self
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{self.op} 需要非空文本或有效引用")
            return self
        if shape == "interval":
            if not isinstance(value, list) or len(value) != 2:
                raise ValueError("区间须包含两个递增数值")
            values = value
        else:
            values = [value]
        if any(type(v) not in (int, float) or abs(v) > 1e308 or not math.isfinite(v) for v in values):
            raise ValueError(f"{self.op} 需要有限数值")
        if len(values) == 2 and values[0] >= values[1]:
            raise ValueError("区间须包含两个递增数值")
        if shape == "integer" and type(value) is not int:
            raise ValueError("整数字段需要整数")
        if self.field == "mineral_area_pct" and any(not 0 <= v <= 100 for v in values):
            raise ValueError("面积占比须在 0 至 100 之间")
        return self


class ConditionGroup(Contract):
    logic: Literal["AND", "OR", "NOT"]
    items: list[Condition | ConditionGroup] = Field(max_length=50)

    @model_validator(mode="after")
    def check_items(self):
        if self.logic == "NOT" and len(self.items) != 1:
            raise ValueError("NOT 必须包含一个条件或条件组")
        if self.logic == "OR" and not self.items:
            raise ValueError("OR 至少包含一个条件")
        return self


class Sort(Contract):
    field: str = Field(min_length=1)
    order: Literal["asc", "desc"] = "asc"
    target: EntityValue | None = None


class QueryIR(Contract):
    version: Literal["1.0"] = "1.0"
    entity_type: str = Field(default="analysis", min_length=1)
    source_scope: list[str] = Field(default_factory=lambda: ["local"], min_length=1, max_length=10)
    conditions: ConditionGroup = Field(default_factory=lambda: ConditionGroup(logic="AND", items=[]))
    candidate_scope: CandidateScope = "all"
    sort: list[Sort] = Field(default_factory=list, max_length=10)
    limit: int = Field(default=20, ge=1, le=1000)

    @model_validator(mode="after")
    def check_size(self):
        def size(group, depth):
            if depth > 10:
                raise ValueError("查询条件嵌套超出上限")
            return sum(size(item, depth + 1) if isinstance(item, ConditionGroup) else 1 for item in group.items)
        if size(self.conditions, 1) > 100:
            raise ValueError("查询条件数量超出上限")
        return self


class StandardRecord(Contract):
    global_id: str
    source_id: str
    entity_type: str
    record_id: str
    unified_borehole_id: str | None = None
    borehole_id: int
    borehole_code: str
    borehole_name: str
    depth: tuple[float, float]
    depth_reference: str | None
    attributes: dict
    statistical_basis: str
    detail_url: str


class RecordChange(Contract):
    record_id: str
    record: StandardRecord | None = None
    deleted: bool = False

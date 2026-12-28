from __future__ import annotations

from enum import StrEnum
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


COLLECTIVE_OPERATORS = (Operator.OUTLIER, Operator.RARE, Operator.DIVERSITY, Operator.ADJACENT, Operator.TYPICAL)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Condition(Contract):
    field: str = Field(min_length=1, max_length=80)
    target: str | int | None = None
    op: Operator
    value: Any = None
    kind: Literal["hard", "soft"] = "hard"

    @model_validator(mode="after")
    def check_value(self):
        if self.op in COLLECTIVE_OPERATORS:
            if self.value is not None or self.target is not None or self.kind != "soft":
                raise ValueError("集合分析算子使用软条件，无需额外目标或条件值")
        elif self.op not in (Operator.HIGH, Operator.LOW) and self.value is None:
            raise ValueError("该算子需要条件值")
        if self.op in (Operator.OVERLAPS, Operator.WITHIN, Operator.RANGE):
            if (not isinstance(self.value, list) or len(self.value) != 2
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in self.value)
                    or not self.value[0] < self.value[1]):
                raise ValueError("区间须包含两个递增数值")
        if self.op in (Operator.GT, Operator.GTE, Operator.LT, Operator.LTE, Operator.EQ, Operator.NEAR):
            if type(self.value) not in (int, float) or not math.isfinite(self.value):
                raise ValueError("数值比较或邻近算子需要有限数值")
        if self.op == Operator.EXACT and not isinstance(self.value, (str, int)):
            raise ValueError("精确匹配需要字符串或实体 ID")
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
    target: str | int | None = None


class QueryIR(Contract):
    version: Literal["1.0"] = "1.0"
    entity_type: str = Field(default="analysis", min_length=1)
    source_scope: list[str] = Field(default_factory=lambda: ["local"], min_length=1, max_length=10)
    conditions: ConditionGroup = Field(default_factory=lambda: ConditionGroup(logic="AND", items=[]))
    candidate_scope: Literal["all"] | list[str] = "all"
    sort: list[Sort] = Field(default_factory=list, max_length=10)
    limit: int = Field(default=20, ge=1, le=1000)

    @model_validator(mode="after")
    def check_scope_and_size(self):
        if self.candidate_scope != "all" and len(self.candidate_scope) > 1000:
            raise ValueError("候选 ID 数量超出查询上限")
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

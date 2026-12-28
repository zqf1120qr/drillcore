import math
import re
from collections import defaultdict
from statistics import mean

from sqlalchemy import select

from app.analysis.composition import difference
from app.data_management.models import Analysis, Borehole
from .analytics import composition, analysis_composition, measure
from .fields import FIELDS
from .knowledge import analysis_chunk, retrieve
from .models import DataSource, FuzzyRule
from .schemas import ConditionGroup, Operator as Op, QueryIR, COLLECTIVE_OPERATORS
from .sources import LocalSource, UnsupportedQuery


def leaves(node):
    if isinstance(node, ConditionGroup):
        for item in node.items:
            yield from leaves(item)
    else:
        yield node


class AnalysisUnavailable(UnsupportedQuery):
    def __init__(self, summary):
        super().__init__(summary["reason"])
        self.summary = summary


def numeric_value(source, record, condition):
    field = condition.field
    if field == "mineral_area_pct":
        target = source._mineral_id(condition.target)
        return composition(record).get(target)
    if field == "mineral_count":
        stats = record.attributes["minerals"]
        return sum(row["pixel_count"] > 0 for row in stats) if stats else None
    if field == "depth":
        return sum(record.depth) / 2
    value = record.attributes.get(field)
    return float(value) if value is not None else None


def fuzzy_scores(session, source, records, condition):
    values = {r.record_id: numeric_value(source, r, condition) for r in records}
    known = sorted(value for value in values.values() if value is not None)
    if not known:
        return values
    if condition.op in (Op.HIGH, Op.LOW):
        rule = session.scalar(select(FuzzyRule).where(FuzzyRule.field == condition.field,
                                                     FuzzyRule.operator == condition.op))
        linear = rule and rule.params.get("method") == "linear"
        if linear:
            a, b = rule.params.get("a"), rule.params.get("b")
            if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in (a, b)) or not a < b:
                raise UnsupportedQuery("模糊规则阈值配置无效")
            def score(value):
                high = max(0, min(1, (value - a) / (b-a)))
                return high if condition.op == Op.HIGH else 1 - high
        else:
            def score(value):
                return sum(v <= value if condition.op == Op.HIGH else v >= value for v in known) / len(known)
        return {key: None if value is None else score(value) for key, value in values.items()}
    if condition.op == Op.NEAR:
        if type(condition.value) not in (int, float) or not math.isfinite(condition.value):
            raise UnsupportedQuery("邻近条件须指定有限数值")
        start = end = condition.value
    else:
        start, end = condition.value
    rule = session.scalar(select(FuzzyRule).where(FuzzyRule.field == condition.field,
                                                  FuzzyRule.operator == condition.op))
    scale = rule.params.get("scale") if rule else None
    if scale is None:
        scale = max(1, end - start, known[-1] - known[0])
    if not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
        raise UnsupportedQuery("模糊邻近规则的距离尺度配置无效")
    if condition.field == "depth":
        return {r.record_id: 1 / (1 + max(start-r.depth[1], r.depth[0]-end, 0) / scale)
                for r in records}
    return {key: None if value is None else 1 / (1 + max(start-value, value-end, 0) / scale)
            for key, value in values.items()}


def semantic_scores(session, records, query):
    if not records:
        return {}
    hits = retrieve(session, query, limit=len(records) or 1, entity_types=["analysis"],
                    source_ids=["local"], entity_ids=[r.record_id for r in records])
    ranks = {hit["entity_id"]: rank for rank, hit in enumerate(hits, 1)}
    tokens = set(re.findall(r"[a-z0-9]+", query.casefold()))
    for phrase in re.findall(r"[\u3400-\u9fff]+", query):
        tokens.update(phrase[i:i+2] for i in range(max(1, len(phrase)-1)))
    keywords = []
    for record in records:
        content = analysis_chunk(record).content.casefold()
        count = sum(token in content for token in tokens)
        if count:
            keywords.append((record.record_id, count))
    keywords.sort(key=lambda item: (-item[1], int(item[0])))
    lexical = {key: rank for rank, (key, _) in enumerate(keywords, 1)}
    active = int(bool(lexical)) + int(bool(ranks))
    return {r.record_id: ((1/(60+ranks[r.record_id]) if r.record_id in ranks else 0) +
                          (1/(60+lexical[r.record_id]) if r.record_id in lexical else 0)) / (active/61)
            if r.record_id in ranks or r.record_id in lexical else None for r in records}


def check_conflicts(ir):
    """只检查必需的 AND 数值约束，保留 OR/NOT 的语义。"""
    def conjuncts(group):
        if group.logic == "AND":
            for item in group.items:
                if isinstance(item, ConditionGroup):
                    yield from conjuncts(item)
                else:
                    yield item

    bounds = {}
    for item in conjuncts(ir.conditions):
        if item.kind != "hard" or item.op not in (Op.GT, Op.GTE, Op.LT, Op.LTE, Op.EQ):
            continue
        key = item.field, item.target
        low, high = bounds.get(key, ((float("-inf"), False), (float("inf"), False)))
        if item.op in (Op.GT, Op.GTE, Op.EQ):
            low = max(low, (item.value, item.op == Op.GT))
        if item.op in (Op.LT, Op.LTE, Op.EQ):
            high = min(high, (item.value, item.op != Op.LT))
        if low[0] > high[0] or (low[0] == high[0] and (low[1] or not high[1])):
            raise UnsupportedQuery(f"字段 {item.field} 的明确数值限制互相冲突，请确认保留哪个限制")
        bounds[key] = low, high
    start = bounds.get(("depth_from", None))
    end = bounds.get(("depth_to", None))
    if start and end and start[0][0] >= end[1][0]:
        raise UnsupportedQuery("起始深度不低于终止深度，请确认深度限制")


def validate(source, ir):
    if ir.entity_type != "analysis" or set(ir.source_scope) != {"local"}:
        raise UnsupportedQuery("当前仅支持本地岩心解译记录")
    registered = source.session.get(DataSource, "local")
    if registered is not None and not registered.enabled:
        raise UnsupportedQuery("本地智能查询数据源已禁用")
    for item in leaves(ir.conditions):
        field = FIELDS.get(item.field)
        if field is None or item.op not in field.operators:
            raise UnsupportedQuery(f"字段 {item.field} 不支持算子 {item.op}")
        if item.field == "mineral_area_pct":
            item.target = source._mineral_id(item.target)
            if item.op in (Op.NEAR, Op.RANGE):
                values = item.value if isinstance(item.value, list) else [item.value]
                if any(not 0 <= value <= 100 for value in values):
                    raise UnsupportedQuery("面积占比须在 0 至 100 之间")
        elif item.target is not None:
            raise UnsupportedQuery(f"{item.field} 不需要目标实体")
        if item.kind == "hard":
            source._condition(item)
        elif item.op in field.executable:
            raise UnsupportedQuery("精确比较须作为硬条件")
        elif item.op in (Op.SEMANTIC, Op.COMPOSITION) and not isinstance(item.value, (str, int)):
            raise UnsupportedQuery("相似度条件需要查询文本或参考岩心 ID")
        elif item.op == Op.COMPOSITION and source.session.get(Analysis, source._parse_id(str(item.value))) is None:
            raise UnsupportedQuery("参考岩心不存在，请选择实际解译记录")
    for order in ir.sort:
        if order.field != "score":
            source._column(order.field, order.target)


def candidate_data(session, ir):
    source = LocalSource(session)
    validate(source, ir)
    check_conflicts(ir)
    conditions = list(leaves(ir.conditions))
    hard = [item for item in conditions if item.kind == "hard"]
    query = select(Analysis.analysis_id, *(source._condition(item) for item in hard)).join(Borehole)
    if ir.candidate_scope != "all":
        query = query.where(Analysis.analysis_id.in_([source._parse_id(key) for key in ir.candidate_scope]))
    # 只将顶层 AND 中必需的硬条件预过滤，OR/NOT 内保留三值逻辑。
    def mandatory_hard(node):
        if all(item.kind == "hard" for item in leaves(node)):
            yield source._condition(node)
        elif isinstance(node, ConditionGroup) and node.logic == "AND":
            for child in node.items:
                yield from mandatory_hard(child)

    for expression in mandatory_hard(ir.conditions):
        query = query.where(expression)
    rows = session.execute(query.order_by(Analysis.analysis_id)).all()
    records = [source.get(str(row[0])) for row in rows]
    records = [record for record in records if record is not None]
    return source, rows, records, hard


def execute(session, ir: QueryIR, diagnostics=None):
    source, rows, records, hard = candidate_data(session, ir)
    conditions = list(leaves(ir.conditions))
    scores = {id(item): {str(row[0]): None if row[i+1] is None else float(row[i+1]) for row in rows}
              for i, item in enumerate(hard)}
    analytics, cache = {}, {}
    if diagnostics is not None:
        diagnostics.update(candidate_count=len(records), matched_count=0, matched_refs=[], analyses=[])
    if not records:
        return []
    for item in conditions:
        if item.kind == "hard":
            continue
        if item.op in COLLECTIVE_OPERATORS:
            if item.op not in analytics:
                metrics, summary = measure(records, item.op, cache)
                if not metrics:
                    raise AnalysisUnavailable(summary)
                analytics[item.op] = metrics
                if diagnostics is not None:
                    diagnostics["analyses"].append(summary)
            scores[id(item)] = {key: metric["score"] for key, metric in analytics[item.op].items()}
        elif item.op == Op.SEMANTIC:
            scores[id(item)] = semantic_scores(session, records, str(item.value))
        elif item.op == Op.COMPOSITION:
            base = source.get(str(item.value))
            if base is None:
                raise UnsupportedQuery("参考岩心不存在")
            reference = analysis_composition(base)
            similarities = {}
            for record in records:
                distance, _ = difference(reference, analysis_composition(record))
                similarities[record.record_id] = None if distance is None else 1 - distance
            scores[id(item)] = similarities
        else:
            scores[id(item)] = fuzzy_scores(session, source, records, item)

    def evaluate(node, key):
        if not isinstance(node, ConditionGroup):
            value = scores[id(node)].get(key)
            category = ("analysis" if node.op in COLLECTIVE_OPERATORS else "semantic" if node.op == Op.SEMANTIC
                        else "composition" if node.op == Op.COMPOSITION else "fuzzy")
            return (None if value is None else value > 0, value,
                    {category: value} if node.kind == "soft" and value is not None else {})
        children = [evaluate(child, key) for child in node.items]
        if node.logic == "NOT":
            truth, score, categories = children[0]
            return (None, None, {}) if truth is None else (1-score > 0, 1-score,
                                                               {k: 1-v for k, v in categories.items()})
        truths = [truth for truth, _, _ in children]
        values = [score for _, score, _ in children if score is not None]
        categories = defaultdict(list)
        for _, _, components in children:
            for category, value in components.items():
                categories[category].append(value)
        if node.logic == "AND":
            truth = False if False in truths else None if None in truths else True
            scores_by_type = {k: min(v) for k, v in categories.items()}
            score = mean(scores_by_type.values()) if scores_by_type else 1
            return truth, (score if truth else 0 if truth is False else None), scores_by_type
        truth = True if True in truths else None if None in truths else False
        if truth is None:
            return None, None, {}
        best = max((child for child in children if child[1] is not None),
                   key=lambda child: child[1], default=(False, 0, {}))
        return truth, best[1], best[2]

    output = []
    for record in records:
        truth, score, _ = evaluate(ir.conditions, record.record_id)
        if truth:
            matches = [{"field": item.field, "target": item.target, "op": item.op,
                        "value": analytics[item.op].get(record.record_id, {}).get("value")
                                 if item.op in COLLECTIVE_OPERATORS else
                                 numeric_value(source, record, item) if item.field in FIELDS and
                                 FIELDS[item.field].data_type in ("number", "integer") else item.value,
                        "score": scores[id(item)].get(record.record_id)} for item in conditions]
            output.append({"record": record.model_dump(mode="json"), "score": score, "matches": matches,
                           "analysis_metrics": [values[record.record_id] for values in analytics.values()
                                                if record.record_id in values]})
    # 缺省按匹配度；显式排序中的缺失值始终排在最后。
    output.sort(key=lambda row: (-row["score"], int(row["record"]["record_id"])))
    records_by_id = {record.record_id: record for record in records}
    for order in reversed(ir.sort):
        def key(row):
            record = records_by_id[row["record"]["record_id"]]
            if order.field == "score":
                return row["score"]
            if FIELDS[order.field].data_type == "string":
                return record.attributes.get(order.field)
            return numeric_value(source, record, order)
        known, unknown = [], []
        for row in output:
            value = key(row)
            if value is None:
                unknown.append(row)
            else:
                known.append((value, row))
        known.sort(key=lambda pair: pair[0], reverse=order.order == "desc")
        output = [row for _, row in known] + unknown
    if diagnostics is not None:
        diagnostics["matched_count"] = len(output)
        diagnostics["matched_refs"] = [row["record"]["global_id"] for row in output]
    return output[:ir.limit]

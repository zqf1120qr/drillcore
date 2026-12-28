import json
from uuid import uuid4

from sqlalchemy import func, select

from app.data_management.repository import list_minerals
from .executor import execute, leaves
from .models import QuerySession, QueryTurn
from .presentation import present
from .schemas import ConditionGroup, Operator as Op, QueryIR
from .sources import LocalSource, UnsupportedQuery


def get_session(session, session_id=None):
    if session_id:
        row = session.scalar(select(QuerySession).where(QuerySession.session_id == session_id).with_for_update())
        if row is None:
            raise LookupError("查询会话不存在")
        return row
    row = QuerySession(session_id=str(uuid4()), current_state={})
    session.add(row)
    session.flush()
    return row


def snapshot(state):
    return {key: state[key] for key in
            ("ir", "result_refs", "matched_refs", "selected", "results", "display_refs", "display_rows", "visible_count", "diagnostics")
            if key in state}


def restore_legacy_state(turns):
    """旧版本未记录提交前快照，用已保存的历史回答恢复其可验证状态。"""
    state, history = {}, []
    for turn in turns:
        if not turn.response:
            raise ValueError("旧版会话缺少历史回答，无法准确恢复")
        response = json.loads(turn.response)
        operation = response.get("operation")
        if response.get("status") == "clarification":
            state["pending"] = {"query": turn.user_input,
                                "options": (response.get("clarification") or {}).get("options", [])}
            continue
        if operation in ("NEW", "ADD", "MODIFY", "REMOVE"):
            if turn.ir_snapshot is None or turn.result_refs is None:
                raise ValueError("旧版会话缺少查询条件或结果引用，无法准确恢复")
            history.append(snapshot(state))
        elif operation == "SELECT":
            if len(response.get("results", [])) != 1:
                raise ValueError("旧版会话缺少选中记录，无法准确恢复")
            history.append(snapshot(state))
            state["selected"] = response["results"][0]["record"]["global_id"]
        elif operation == "RESET":
            history.append(snapshot(state))
            state = {}
        elif operation == "UNDO":
            if not history:
                raise ValueError("旧版会话撤销历史不完整，无法准确恢复")
            state = history.pop()
        elif operation not in ("KNOWLEDGE", "ANSWER"):
            raise ValueError("旧版会话包含无法识别的操作，无法准确恢复")
        if operation in ("NEW", "ADD", "MODIFY", "REMOVE", "UNDO") and turn.ir_snapshot is not None:
            results = response.get("results", [])
            refs = [item["record"]["global_id"] for item in results]
            if refs != turn.result_refs:
                raise ValueError("旧版会话结果引用不一致，无法准确恢复")
            state.update(ir=turn.ir_snapshot, results=results, result_refs=refs, selected=None)
        if operation not in ("KNOWLEDGE", "ANSWER"):
            state["undo"] = list(history)
        state.pop("pending", None)
    return state


def condition_edit(group, predicate, transform):
    items = []
    for item in group.items:
        if isinstance(item, ConditionGroup):
            child = condition_edit(item, predicate, transform)
            if child.items:
                items.append(child)
        elif predicate(item):
            changed = transform(item)
            if changed is not None:
                items.append(changed)
        else:
            items.append(item)
    if not items:
        return ConditionGroup(logic="AND", items=[])
    return ConditionGroup(logic=group.logic, items=items)


def visible_refs(state):
    refs = state.get("display_refs", state.get("result_refs", []))
    return refs[:state.get("visible_count")]


def resolve_reference(state, reference):
    if reference == "selected":
        if state.get("selected"):
            return state["selected"]
        raise UnsupportedQuery("当前未选定岩心，请指定结果序号或记录 ID")
    if isinstance(reference, str) and reference.startswith("@"):
        refs = visible_refs(state)
        ordinal = reference[1:]
        if ordinal.isdecimal() and 1 <= int(ordinal) <= len(refs):
            return refs[int(ordinal) - 1]
        raise UnsupportedQuery(f"当前展示结果共 {len(refs)} 条，所指定的序号不存在")
    return f"local:analysis:{reference}" if str(reference).isdecimal() else str(reference)


def apply_query(session, state, operation, ir=None, target=None):
    """执行已校验的查询指令，只有操作完成才生成新的有效状态。"""
    history = list(state.get("undo", []))
    source = LocalSource(session)
    prior = QueryIR.model_validate(state["ir"]) if operation in ("ADD", "REMOVE") and state.get("ir") else None
    if operation == "UNDO":
        if not history:
            raise UnsupportedQuery("当前没有可撤销的查询条件")
        next_state = {**history.pop(), "undo": history}
        return next_state, next_state.get("results", []), next_state.get("diagnostics", {})
    if operation == "RESET":
        return {"undo": [*history, snapshot(state)]}, [], {}
    if operation == "SELECT":
        identifier = resolve_reference(state, target)
        record = source.get(identifier)
        if record is None:
            raise UnsupportedQuery("指定的岩心记录不存在")
        next_state = {**state, "selected": identifier, "undo": [*history, snapshot(state)]}
        return next_state, [{"record": record.model_dump(mode="json"), "matches": []}], {}
    if operation == "ADD":
        if prior is None or ir is None:
            raise UnsupportedQuery("请先执行查询并提供新增条件")
        # 拒绝重复追加同一约束，避免无效操作占用撤销历史。
        existing = list(leaves(prior.conditions))
        if (ir.conditions.items and all(item in existing for item in ir.conditions.items)
                and not ir.sort and ir.candidate_scope == "all" and "limit" not in ir.model_fields_set):
            raise UnsupportedQuery("条件已存在，请核对操作是新增、修改还是移除")
        updates = {"conditions": ConditionGroup(logic="AND", items=[prior.conditions, ir.conditions])}
        if ir.candidate_scope != "all":
            updates["candidate_scope"] = ir.candidate_scope
        if ir.sort:
            updates["sort"] = ir.sort
        if "limit" in ir.model_fields_set:
            updates["limit"] = ir.limit
        ir = prior.model_copy(update=updates)
    elif operation == "REMOVE":
        if prior is None or not target:
            raise UnsupportedQuery("请指定要移除的现有查询条件")
        def matches(item):
            if target.startswith("mineral_area_pct:"):
                mineral = target.split(":", 1)[1]
                mineral = int(mineral) if mineral.isdecimal() else mineral
                return (item.field == "mineral_area_pct" and
                        source._mineral_id(item.target) == source._mineral_id(mineral))
            return item.field == target or (target == "depth" and item.field.startswith("depth"))
        if not any(matches(item) for item in leaves(prior.conditions)):
            raise UnsupportedQuery("当前查询没有指定的条件")
        ir = prior.model_copy(update={"conditions": condition_edit(prior.conditions, matches, lambda item: None)})
    elif operation not in ("NEW", "MODIFY"):
        raise UnsupportedQuery("不支持该操作")
    if ir is None:
        raise UnsupportedQuery("缺少查询条件")
    ir = QueryIR.model_validate(ir.model_dump(mode="json"))
    if ir.candidate_scope != "all":
        ir.candidate_scope = [resolve_reference(state, ref) for ref in ir.candidate_scope]
    for item in leaves(ir.conditions):
        if item.op == Op.COMPOSITION:
            item.value = resolve_reference(state, item.value)
    diagnostics = {}
    results = execute(session, ir, diagnostics)
    # 完整匹配只保存有序 ID，查询上限只影响返回行。
    matched = diagnostics.pop("matched_refs")
    next_state = {"ir": ir.model_dump(mode="json"), "results": results,
                  "result_refs": matched[:ir.limit], "selected": None,
                  "diagnostics": diagnostics, "undo": [*history, snapshot(state)]}
    if len(matched) > len(results):
        next_state["matched_refs"] = matched
    return next_state, results, diagnostics


def process(session, row, query, operation=None, ir=None, target=None, visible_count=None):
    # 自然语言和 /refine 共用确定性查询执行和事务提交。
    from .agent import run_agent
    before = row.current_state
    response = {"session_id": row.session_id, "status": "ok", "answer": "", "results": [],
                "suggested_questions": [], "clarification": None, "operation": operation, "references": []}
    if operation is None:
        state, answer = run_agent(session, row.session_id, query, before, visible_count)
        response.update(answer)
    else:
        try:
            state, results, diagnostics = apply_query(session, before, operation, ir, target)
            if operation in ("NEW", "ADD", "MODIFY", "REMOVE") and not results:
                response["status"] = "no_results"
            response.update(results=results, matched_count=diagnostics.get("matched_count", len(results)),
                            display_limit=5,
                            analysis_summaries=diagnostics.get("analyses", []),
                            answer=f"共匹配 {diagnostics.get('matched_count', len(results))} 条，返回 {len(results)} 条记录。" if operation not in ("UNDO", "RESET")
                            else ("已恢复上一查询状态。" if operation == "UNDO" else "已清空查询条件。"))
        except (UnsupportedQuery, ValueError) as exc:
            state = before
            response.update(status="error", answer=str(exc))
    if response["results"]:
        state["visible_count"] = min(len(response["results"]), response.get("display_limit") or len(response["results"]))
        if response["results"] == state.get("results", []):
            state.pop("display_refs", None)
            state.pop("display_rows", None)
        else:
            state["display_refs"] = [item["record"]["global_id"] for item in response["results"]]
            state["display_rows"] = response["results"]
    elif response["operation"] != "ANSWER" and response["status"] != "error":
        state["display_refs"] = []
        state.pop("display_rows", None)
        state["visible_count"] = 0
    title = response.pop("title", None)
    if row.title is None and not session.scalar(select(QueryTurn.turn_id).where(QueryTurn.session_id == row.session_id).limit(1)):
        row.title = (title.strip()[:80] if title and title.strip() else query.strip().replace("\n", " ")[:36])
    response = present(response, {m.mineral_id: m.mineral_name for m in list_minerals(session)})
    row.current_state = state
    row.updated_at = func.now()
    turn_no = session.scalar(select(func.coalesce(func.max(QueryTurn.turn_no), 0)).where(
        QueryTurn.session_id == row.session_id)) + 1
    turn = QueryTurn(session_id=row.session_id, turn_no=turn_no, user_input=query,
                     ir_snapshot=state.get("ir"), result_refs=state.get("result_refs"), state_before=before)
    session.add(turn)
    session.flush()
    response["turn_id"] = turn.turn_id
    turn.response = json.dumps(response, ensure_ascii=False)
    return response

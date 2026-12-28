import json
from importlib.util import find_spec
from typing import Literal
from pathlib import Path
from urllib.request import urlopen

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError

from app.data_management.database import SessionLocal
from app.data_management.repository import list_minerals
from . import config
from .llm import ModelOutputError, ModelUnavailable
from .models import DataSource, QuerySession, QueryTurn, SemanticIndex
from .presentation import present
from .schemas import QueryIR
from .sources import LocalSource
from .state import get_session, process, restore_legacy_state

router = APIRouter(prefix="/api/query", tags=["智能查询"])


class ExecuteRequest(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1, max_length=2000)
    visible_count: int | None = Field(default=None, ge=0, le=1000)


class RefineRequest(BaseModel):
    session_id: str
    operation: Literal["NEW", "ADD", "MODIFY", "REMOVE", "SELECT", "RESET", "UNDO"]
    ir: QueryIR | None = None
    target: str | None = None


class UndoRequest(BaseModel):
    expected_turn_id: int = Field(gt=0)


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def history_payload(session, session_id):
    turns = session.scalars(select(QueryTurn).where(QueryTurn.session_id == session_id).order_by(QueryTurn.turn_no)).all()
    names = {mineral.mineral_id: mineral.mineral_name for mineral in list_minerals(session)}
    payload = []
    for turn in turns:
        response = present(json.loads(turn.response), names) if turn.response else None
        if response is not None:
            response["turn_id"] = turn.turn_id
        payload.append({"turn_id": turn.turn_id, "user_input": turn.user_input, "response": response})
    return {"session_id": session_id, "turns": payload}


def run(session_id, query, operation=None, ir=None, target=None, visible_count=None):
    try:
        with SessionLocal.begin() as session:
            config.ensure_local_database(session)
            row = get_session(session, session_id)
            return process(session, row, query, operation, ir, target, visible_count)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ModelUnavailable as exc:
        detail = "模型调用超时" if "超时" in str(exc) else str(exc)[:160]
        raise HTTPException(503, f"{detail}，原查询状态已保留，请稍后重试。") from exc
    except ModelOutputError as exc:
        raise HTTPException(502, f"查询未完成，原状态已保留。{str(exc)[:160]}") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, "智能查询数据库暂不可用，请稍后重试。") from exc
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise HTTPException(500, "查询数据处理失败，原查询状态已保留。") from exc


@router.post("/execute")
def execute(request: ExecuteRequest):
    if not request.text.strip():
        raise HTTPException(422, "请输入查询内容")
    return run(request.session_id, request.text, visible_count=request.visible_count)


@router.post("/refine")
def refine(request: RefineRequest):
    return run(request.session_id, request.operation, request.operation, request.ir, request.target)


@router.get("/sessions")
def sessions():
    with SessionLocal() as session:
        first = select(QueryTurn.user_input).where(QueryTurn.session_id == QuerySession.session_id).order_by(
            QueryTurn.turn_no).limit(1).scalar_subquery()
        return [{"session_id": row.session_id, "title": row.title or (title or "新查询")[:36], "updated_at": row.updated_at}
                for row, title in session.execute(select(QuerySession, first).order_by(QuerySession.updated_at.desc()))]


@router.get("/sessions/{session_id}")
def session_history(session_id: str):
    with SessionLocal() as session:
        row = session.scalar(select(QuerySession).where(QuerySession.session_id == session_id).with_for_update())
        if row is None:
            raise HTTPException(404, "查询会话不存在")
        return history_payload(session, session_id)


@router.post("/sessions/{session_id}/undo")
def undo_turn(session_id: str, request: UndoRequest):
    with SessionLocal.begin() as session:
        config.ensure_local_database(session)
        try:
            row = get_session(session, session_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        latest = session.scalar(select(QueryTurn).where(QueryTurn.session_id == session_id)
                                .order_by(QueryTurn.turn_no.desc()).limit(1))
        if latest is None or latest.turn_id != request.expected_turn_id:
            raise HTTPException(409, "会话已变化，请刷新后再撤销。")
        if latest.state_before is not None:
            state = latest.state_before
        else:
            previous = session.scalars(select(QueryTurn).where(QueryTurn.session_id == session_id,
                    QueryTurn.turn_no < latest.turn_no).order_by(QueryTurn.turn_no)).all()
            try:
                state = restore_legacy_state(previous)
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(409, "旧版历史记录不足，无法安全恢复该轮之前的状态。") from exc
        row.current_state = state
        row.updated_at = func.now()
        removed = latest.user_input
        session.delete(latest)
        session.flush()
        return {**history_payload(session, session_id), "removed_input": removed}


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    with SessionLocal.begin() as session:
        config.ensure_local_database(session)
        try:
            row = get_session(session, session_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        session.delete(row)
    return {"deleted": True}


@router.patch("/sessions/{session_id}")
def rename_session(session_id: str, request: RenameRequest):
    title = request.title.strip()
    if not title:
        raise HTTPException(422, "会话名称不能为空")
    with SessionLocal.begin() as session:
        config.ensure_local_database(session)
        try:
            row = get_session(session, session_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        row.title = title
        row.updated_at = func.now()
    return {"session_id": session_id, "title": title}


@router.get("/sources")
def sources():
    with SessionLocal() as session:
        return [{"source_id": row.source_id, "source_type": row.source_type,
                 "enabled": row.enabled, "capabilities": row.capabilities}
                for row in session.scalars(select(DataSource))]


@router.get("/health")
def health():
    with SessionLocal() as session:
        source = LocalSource(session).health()
        indexed = session.scalar(select(func.count()).select_from(SemanticIndex).where(
            SemanticIndex.embedding_version == config.EMBEDDING_VERSION,
            SemanticIndex.embedding.is_not(None))) if source["available"] else None
    try:
        with urlopen(config.OLLAMA_URL.rstrip("/") + "/api/tags", timeout=min(config.LLM_TIMEOUT, 5)) as response:
            models = json.load(response).get("models", [])
        llm = {"available": any(model.get("name") == config.LLM_MODEL for model in models)}
    except (OSError, ValueError):
        llm = {"available": False}
    embedding_configured = bool(config.EMBEDDING_PATH and Path(config.EMBEDDING_PATH).is_dir()
                                and find_spec("FlagEmbedding"))
    return {"source": source, "llm": {**llm, "model": config.LLM_MODEL},
            "embedding": {"configured": embedding_configured,
                          "model": config.EMBEDDING_MODEL, "indexed": indexed}}

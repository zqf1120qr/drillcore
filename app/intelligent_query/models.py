from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.data_management.models import Base


class DomainTerm(Base):
    __tablename__ = "domain_term"
    __table_args__ = (UniqueConstraint("term_type", "entity_id", "source"),)

    term_id: Mapped[int] = mapped_column(primary_key=True)
    term_type: Mapped[str] = mapped_column(Text)
    canonical_name: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list] = mapped_column(JSONB)
    entity_id: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)


class FuzzyRule(Base):
    __tablename__ = "fuzzy_rule"
    __table_args__ = (UniqueConstraint("field", "rule_key"),)

    rule_id: Mapped[int] = mapped_column(primary_key=True)
    rule_key: Mapped[str] = mapped_column(Text)
    field: Mapped[str] = mapped_column(Text)
    operator: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSONB)
    version: Mapped[str] = mapped_column(Text)


class DataSource(Base):
    __tablename__ = "data_source"

    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source_type: Mapped[str] = mapped_column(Text)
    capabilities: Mapped[dict] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(server_default="true")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_document"
    __table_args__ = (UniqueConstraint("source_id", "source_uri", "version"),)

    document_id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_source.source_id"))
    title: Mapped[str] = mapped_column(Text)
    source_uri: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    associations: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SemanticIndex(Base):
    __tablename__ = "semantic_index"
    __table_args__ = (
        UniqueConstraint("source_id", "entity_type", "entity_id", "chunk_id", "embedding_version"),
    )

    index_id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_source.source_id"))
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[str] = mapped_column(Text)
    chunk_id: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list | None] = mapped_column(Vector(1024))
    attributes: Mapped[dict] = mapped_column("metadata", JSONB)
    content_hash: Mapped[str] = mapped_column(String(64))
    embedding_version: Mapped[str] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class QuerySession(Base):
    __tablename__ = "query_session"

    session_id: Mapped[str] = mapped_column(Text, primary_key=True)
    title: Mapped[str | None] = mapped_column(String(80))
    current_state: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QueryTurn(Base):
    __tablename__ = "query_turn"
    __table_args__ = (UniqueConstraint("session_id", "turn_no"),)

    turn_id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("query_session.session_id", ondelete="CASCADE"))
    turn_no: Mapped[int]
    user_input: Mapped[str] = mapped_column(Text)
    ir_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    result_refs: Mapped[list | None] = mapped_column(JSONB)
    response: Mapped[str | None] = mapped_column(Text)
    state_before: Mapped[dict | None] = mapped_column(JSONB)

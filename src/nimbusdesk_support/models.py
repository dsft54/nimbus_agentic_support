from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from pgvector.sqlalchemy import Vector


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "plan IN ('Starter', 'Team', 'Business')",
            name="ck_accounts_plan",
        ),
        CheckConstraint("region IN ('eu', 'us')", name="ck_accounts_region"),
    )

    tenant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    plan: Mapped[str] = mapped_column(String(32))
    region: Mapped[str] = mapped_column(String(8))
    storage_used_gib: Mapped[int] = mapped_column(Integer)
    storage_limit_gib: Mapped[int] = mapped_column(Integer)


class Identity(Base):
    __tablename__ = "identities"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'operator')",
            name="ck_identities_role",
        ),
    )

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.tenant_id", ondelete="RESTRICT"),
        index=True,
    )
    role: Mapped[str] = mapped_column(String(16))


class ServiceStatus(Base):
    __tablename__ = "service_statuses"
    __table_args__ = (
        CheckConstraint(
            "status IN ('operational', 'degraded', 'outage')",
            name="ck_service_statuses_status",
        ),
        CheckConstraint(
            "region IN ('eu', 'us')",
            name="ck_service_statuses_region",
        ),
    )

    service_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    region: Mapped[str] = mapped_column(String(8), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    incident_id: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint(
            "priority IN ('P1', 'P2', 'P3')",
            name="ck_tickets_priority",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'closed')",
            name="ck_tickets_status",
        ),
        Index("ix_tickets_tenant_user", "tenant_id", "user_id"),
    )

    ticket_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("identities.user_id", ondelete="RESTRICT"),
    )
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("accounts.tenant_id", ondelete="RESTRICT"),
    )
    service_id: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(256))
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(2))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class TicketCreationRequest(Base):
    __tablename__ = "ticket_creation_requests"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("identities.user_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        primary_key=True,
    )
    request_hash: Mapped[str] = mapped_column(String(64))
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.ticket_id", ondelete="RESTRICT"),
        unique=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Conversation(Base):
    __tablename__ = "conversations"

    conversation_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("identities.user_id", ondelete="RESTRICT"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class TicketProposal(Base):
    __tablename__ = "ticket_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'superseded', 'confirmed')",
            name="ck_ticket_proposals_status",
        ),
        UniqueConstraint(
            "conversation_id",
            "revision",
            name="uq_ticket_proposals_conversation_revision",
        ),
        Index("ix_ticket_proposals_user", "user_id"),
    )

    proposal_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="RESTRICT"),
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("identities.user_id", ondelete="RESTRICT"),
    )
    revision: Mapped[int] = mapped_column(Integer)
    service_id: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(256))
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(2))
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    ticket_id: Mapped[str | None] = mapped_column(
        ForeignKey("tickets.ticket_id", ondelete="RESTRICT"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )


class MemoryRecord(Base):
    __tablename__ = "memory_records"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "memory_key",
            name="uq_memory_records_user_key",
        ),
        Index("ix_memory_records_user", "user_id"),
    )

    memory_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("identities.user_id", ondelete="RESTRICT"),
    )
    memory_key: Mapped[str] = mapped_column(String(128))
    value: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class MemoryEmbedding(Base):
    __tablename__ = "memory_embeddings"

    memory_id: Mapped[str] = mapped_column(
        ForeignKey("memory_records.memory_id", ondelete="CASCADE"),
        primary_key=True,
    )
    version: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('public', 'tenant', 'operator')",
            name="ck_knowledge_documents_scope",
        ),
        CheckConstraint(
            "status IN ('current', 'obsolete')",
            name="ck_knowledge_documents_status",
        ),
        CheckConstraint(
            "source_kind IN ('manual', 'imported_note')",
            name="ck_knowledge_documents_source_kind",
        ),
        CheckConstraint(
            "(scope = 'public' AND tenant_id IS NULL) OR "
            "(scope IN ('tenant', 'operator') AND tenant_id IS NOT NULL)",
            name="ck_knowledge_documents_scope_tenant",
        ),
        Index(
            "uq_knowledge_documents_current",
            "document_id",
            unique=True,
            postgresql_where=text("status = 'current'"),
        ),
    )

    document_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(256))
    text: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(String(16))
    tenant_id: Mapped[str | None] = mapped_column(
        ForeignKey("accounts.tenant_id", ondelete="RESTRICT"),
    )
    status: Mapped[str] = mapped_column(String(16))
    source_kind: Mapped[str] = mapped_column(String(32))
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "version"],
            [
                "knowledge_documents.document_id",
                "knowledge_documents.version",
            ],
            ondelete="CASCADE",
        ),
    )

    document_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    chunk_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class SupportRequest(Base):
    __tablename__ = "support_requests"
    __table_args__ = (
        CheckConstraint(
            "state IN "
            "('running', 'completed', 'failed', 'cancelled', "
            "'limit_exceeded')",
            name="ck_support_requests_state",
        ),
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_support_requests_user_idempotency",
        ),
        Index(
            "ix_support_requests_conversation_state",
            "conversation_id",
            "state",
        ),
    )

    request_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="RESTRICT"),
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("identities.user_id", ondelete="RESTRICT"),
    )
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(32), default="running")
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    response_text: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(64))
    config_version: Mapped[str] = mapped_column(
        String(64),
        default="baseline",
    )
    trace_id: Mapped[str | None] = mapped_column(String(32))
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    llm_retries: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ttft_ms: Mapped[float | None] = mapped_column()
    duration_ms: Mapped[float | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_messages_role",
        ),
        UniqueConstraint(
            "request_id",
            "role",
            name="uq_messages_request_role",
        ),
        Index(
            "ix_messages_conversation_created",
            "conversation_id",
            "created_at",
        ),
    )

    message_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.conversation_id", ondelete="RESTRICT"),
    )
    request_id: Mapped[str] = mapped_column(
        ForeignKey("support_requests.request_id", ondelete="RESTRICT"),
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

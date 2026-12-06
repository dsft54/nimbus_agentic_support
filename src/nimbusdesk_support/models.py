from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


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

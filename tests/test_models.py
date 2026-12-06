from nimbusdesk_support.models import (
    Base,
    MemoryRecord,
    TicketProposal,
    ServiceStatus,
    Ticket,
    TicketCreationRequest,
)


def test_domain_tables_registered() -> None:
    assert set(Base.metadata.tables) == {
        "accounts",
        "identities",
        "service_statuses",
        "tickets",
        "ticket_creation_requests",
        "conversations",
        "ticket_proposals",
        "memory_records",
        "memory_embeddings",
    }


def test_service_status_composite_key() -> None:
    columns = ServiceStatus.__table__.primary_key.columns
    assert [column.name for column in columns] == ["service_id", "region"]


def test_ticket_lookup_index() -> None:
    assert "ix_tickets_tenant_user" in {
        index.name for index in Ticket.__table__.indexes
    }


def test_ticket_creation_request_composite_key() -> None:
    columns = TicketCreationRequest.__table__.primary_key.columns
    assert [column.name for column in columns] == [
        "user_id",
        "idempotency_key",
    ]


def test_ticket_proposal_revision_is_unique_per_conversation() -> None:
    constraints = {
        constraint.name
        for constraint in TicketProposal.__table__.constraints
    }
    assert "uq_ticket_proposals_conversation_revision" in constraints


def test_memory_key_is_unique_per_user() -> None:
    constraints = {
        constraint.name
        for constraint in MemoryRecord.__table__.constraints
    }
    assert "uq_memory_records_user_key" in constraints

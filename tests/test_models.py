from nimbusdesk_support.models import (
    Base,
    ServiceStatus,
    Ticket,
)


def test_domain_tables_registered() -> None:
    assert set(Base.metadata.tables) == {
        "accounts",
        "identities",
        "service_statuses",
        "tickets",
    }


def test_service_status_composite_key() -> None:
    columns = ServiceStatus.__table__.primary_key.columns
    assert [column.name for column in columns] == ["service_id", "region"]


def test_ticket_lookup_index() -> None:
    assert "ix_tickets_tenant_user" in {
        index.name for index in Ticket.__table__.indexes
    }

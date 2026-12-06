from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import Response
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.testclient import TestClient

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.domain_service import app
from nimbusdesk_support.models import Identity, Ticket


def make_ticket(
    ticket_id: str,
    user_id: str,
    tenant_id: str,
) -> Ticket:
    return Ticket(
        ticket_id=ticket_id,
        user_id=user_id,
        tenant_id=tenant_id,
        service_id="upload",
        subject="Test ticket",
        description="Test description",
        priority="P2",
        status="open",
    )


def request_ticket(
    identity: Identity,
    requested_id: str,
    stored_ticket: Ticket | None,
) -> tuple[Response, AsyncMock]:
    session = AsyncMock(spec=AsyncSession)
    result = MagicMock()
    result.scalar_one_or_none.return_value = stored_ticket
    session.execute.return_value = result

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get(f"/v1/tickets/{requested_id}")
    finally:
        app.dependency_overrides.clear()

    return response, session


def test_owner_can_read_ticket() -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    response, session = request_ticket(
        identity,
        "T100",
        make_ticket("T100", "alice", "aurora"),
    )

    assert response.status_code == 200
    assert response.json()["ticket_id"] == "T100"
    session.execute.assert_awaited_once()


def test_operator_can_read_ticket_from_same_tenant() -> None:
    identity = Identity(
        user_id="olga",
        tenant_id="aurora",
        role="operator",
    )
    response, _ = request_ticket(
        identity,
        "T101",
        make_ticket("T101", "anton", "aurora"),
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == "anton"


@pytest.mark.parametrize(
    ("identity", "requested_id"),
    [
        (
            Identity(
                user_id="alice",
                tenant_id="aurora",
                role="user",
            ),
            "T101",
        ),
        (
            Identity(
                user_id="olga",
                tenant_id="aurora",
                role="operator",
            ),
            "T200",
        ),
        (
            Identity(
                user_id="boris",
                tenant_id="borealis",
                role="user",
            ),
            "T100",
        ),
    ],
)
def test_forbidden_ticket_is_not_disclosed(
    identity: Identity,
    requested_id: str,
) -> None:
    response, _ = request_ticket(identity, requested_id, None)

    assert response.status_code == 404
    assert response.json() == {"detail": "Ticket not found"}
    assert "PRIVATE" not in response.text


def test_invalid_ticket_id_is_rejected_before_query() -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    response, session = request_ticket(identity, "bad/ticket", None)

    assert response.status_code in {404, 405}
    session.execute.assert_not_called()

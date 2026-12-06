from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

from httpx import Response
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.testclient import TestClient

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.domain_service import app
from nimbusdesk_support.models import (
    Account,
    Identity,
    ServiceStatus,
    Ticket,
    TicketCreationRequest,
)
from nimbusdesk_support.ticket_creation import ticket_request_hash
from nimbusdesk_support.ticket_schemas import TicketCreateRequest


def request_creation(
    identity: Identity,
    session: AsyncMock,
    payload: dict[str, str],
    idempotency_key: str = "test-key",
) -> Response:
    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            return client.post(
                "/v1/tickets",
                json=payload,
                headers={"Idempotency-Key": idempotency_key},
            )
    finally:
        app.dependency_overrides.clear()


def make_identity() -> Identity:
    return Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )


def make_payload() -> dict[str, str]:
    return {
        "service_id": "search",
        "subject": "Test subject",
        "description": "Test description",
        "priority": "P3",
    }


def make_existing_result(
    value: TicketCreationRequest | None,
) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


def test_repeat_returns_stored_ticket() -> None:
    identity = make_identity()
    payload = make_payload()
    request_hash = ticket_request_hash(
        identity,
        TicketCreateRequest.model_validate(payload),
    )
    existing = TicketCreationRequest(
        user_id="alice",
        idempotency_key="test-key",
        request_hash=request_hash,
        ticket_id="T-EXISTING",
    )
    stored_ticket = Ticket(
        ticket_id="T-EXISTING",
        user_id="alice",
        tenant_id="aurora",
        service_id="search",
        subject="Test subject",
        description="Test description",
        priority="P3",
        status="open",
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        MagicMock(),
        make_existing_result(existing),
    ]
    session.get.return_value = stored_ticket

    response = request_creation(identity, session, payload)

    assert response.status_code == 201
    assert response.json()["ticket_id"] == "T-EXISTING"
    session.add_all.assert_not_called()
    session.commit.assert_not_called()


def test_same_key_with_different_content_returns_409() -> None:
    identity = make_identity()
    existing = TicketCreationRequest(
        user_id="alice",
        idempotency_key="test-key",
        request_hash="different-hash",
        ticket_id="T-EXISTING",
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        MagicMock(),
        make_existing_result(existing),
    ]

    response = request_creation(identity, session, make_payload())

    assert response.status_code == 409
    session.add_all.assert_not_called()
    session.commit.assert_not_called()


def test_new_request_creates_ticket_and_idempotency_record() -> None:
    identity = make_identity()
    account = Account(
        tenant_id="aurora",
        name="Aurora",
        plan="Team",
        region="eu",
        storage_used_gib=480,
        storage_limit_gib=500,
    )
    service_status = ServiceStatus(
        service_id="search",
        region="eu",
        status="operational",
        incident_id=None,
        description="OK",
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        MagicMock(),
        make_existing_result(None),
    ]
    session.get.side_effect = [account, service_status]

    response = request_creation(identity, session, make_payload())

    assert response.status_code == 201
    assert response.json()["ticket_id"].startswith("T")
    session.add_all.assert_called_once()
    session.commit.assert_awaited_once()


def test_invalid_priority_is_rejected_before_database() -> None:
    session = AsyncMock(spec=AsyncSession)
    payload = make_payload()
    payload["priority"] = "P4"

    response = request_creation(make_identity(), session, payload)

    assert response.status_code == 422
    session.execute.assert_not_called()

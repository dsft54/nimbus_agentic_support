from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.app import app
from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.clients import get_domain_client
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import (
    Conversation,
    Identity,
    TicketProposal,
)
from nimbusdesk_support.ticket_creation import ticket_request_hash
from nimbusdesk_support.ticket_schemas import TicketCreateRequest


def result_with(value: object) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


def make_identity() -> Identity:
    return Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )


def make_proposal(proposal_id: str = "P1", revision: int = 1) -> TicketProposal:
    identity = make_identity()
    payload = TicketCreateRequest(
        service_id="upload",
        subject="Confirmation test",
        description="Test description",
        priority="P2",
    )
    return TicketProposal(
        proposal_id=proposal_id,
        conversation_id="C1",
        user_id="alice",
        revision=revision,
        service_id=payload.service_id,
        subject=payload.subject,
        description=payload.description,
        priority=payload.priority,
        content_hash=ticket_request_hash(identity, payload),
        status="draft",
        ticket_id=None,
        confirmed_at=None,
    )


def confirm_request(
    proposal: TicketProposal,
    latest: TicketProposal,
    client: AsyncMock,
) -> httpx.Response:
    identity = make_identity()
    session = AsyncMock(spec=AsyncSession)
    conversation = Conversation(
        conversation_id="C1",
        user_id="alice",
    )
    session.execute.side_effect = [
        result_with("C1"),
        result_with(conversation),
        result_with(latest),
    ]
    session.get.return_value = proposal

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    async def fake_domain_client() -> AsyncIterator[httpx.AsyncClient]:
        yield client

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    app.dependency_overrides[get_domain_client] = fake_domain_client
    try:
        with TestClient(app) as http_client:
            response = http_client.post(
                f"/v1/proposals/{proposal.proposal_id}/confirm",
                headers={
                    "Authorization": "Bearer test-token",
                    "Idempotency-Key": "confirm-test-key",
                },
            )
    finally:
        app.dependency_overrides.clear()

    response.session = session
    return response


def test_latest_draft_is_confirmed() -> None:
    proposal = make_proposal()
    domain_client = AsyncMock(spec=httpx.AsyncClient)
    domain_client.post.return_value = httpx.Response(
        201,
        json={
            "ticket_id": "T-CONFIRMED",
            "user_id": "alice",
            "tenant_id": "aurora",
            "service_id": "upload",
            "subject": "Confirmation test",
            "description": "Test description",
            "priority": "P2",
            "status": "open",
        },
    )

    response = confirm_request(proposal, proposal, domain_client)

    assert response.status_code == 200
    assert response.json()["ticket_id"] == "T-CONFIRMED"
    assert proposal.status == "confirmed"
    assert proposal.ticket_id == "T-CONFIRMED"
    response.session.commit.assert_awaited_once()
    domain_client.post.assert_awaited_once()


def test_superseded_proposal_is_rejected_without_domain_call() -> None:
    old = make_proposal("P1", revision=1)
    latest = make_proposal("P2", revision=2)
    domain_client = AsyncMock(spec=httpx.AsyncClient)

    response = confirm_request(old, latest, domain_client)

    assert response.status_code == 409
    assert old.status == "draft"
    response.session.commit.assert_not_called()
    domain_client.post.assert_not_called()


def test_domain_failure_leaves_proposal_draft() -> None:
    proposal = make_proposal()
    domain_client = AsyncMock(spec=httpx.AsyncClient)
    domain_client.post.return_value = httpx.Response(500)

    response = confirm_request(proposal, proposal, domain_client)

    assert response.status_code == 503
    assert proposal.status == "draft"
    response.session.commit.assert_not_called()

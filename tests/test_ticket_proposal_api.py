from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

from httpx import Response
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.testclient import TestClient

from nimbusdesk_support.app import app
from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import (
    Conversation,
    Identity,
    TicketProposal,
)


def result_with(value: object) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


def override_dependencies(
    identity: Identity,
    session: AsyncMock,
) -> None:
    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session


def make_identity() -> Identity:
    return Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )


def make_payload() -> dict[str, str]:
    return {
        "service_id": "upload",
        "subject": "Proposal test",
        "description": "Initial proposal",
        "priority": "P2",
    }


def test_conversation_creation() -> None:
    session = AsyncMock(spec=AsyncSession)
    override_dependencies(make_identity(), session)
    try:
        with TestClient(app) as client:
            response = client.post("/v1/conversations")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["user_id"] == "alice"
    session.add.assert_called_once()
    session.commit.assert_awaited_once()


def test_first_proposal_has_revision_one() -> None:
    conversation = Conversation(
        conversation_id="C1",
        user_id="alice",
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(conversation),
        result_with(None),
    ]
    override_dependencies(make_identity(), session)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/v1/conversations/C1/ticket-proposals",
                json=make_payload(),
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["revision"] == 1
    assert response.json()["status"] == "draft"
    assert response.json()["ticket_id"] is None
    session.commit.assert_awaited_once()


def test_changed_proposal_supersedes_previous_revision() -> None:
    conversation = Conversation(
        conversation_id="C1",
        user_id="alice",
    )
    previous = TicketProposal(
        proposal_id="P1",
        conversation_id="C1",
        user_id="alice",
        revision=1,
        service_id="upload",
        subject="Old subject",
        description="Old description",
        priority="P2",
        content_hash="old-hash",
        status="draft",
        ticket_id=None,
        confirmed_at=None,
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(conversation),
        result_with(previous),
    ]
    override_dependencies(make_identity(), session)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/v1/conversations/C1/ticket-proposals",
                json=make_payload(),
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["revision"] == 2
    assert previous.status == "superseded"


def test_foreign_conversation_returns_404() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [result_with(None)]
    override_dependencies(make_identity(), session)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/v1/conversations/FOREIGN/ticket-proposals",
                json=make_payload(),
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    session.add.assert_not_called()
    session.commit.assert_not_called()

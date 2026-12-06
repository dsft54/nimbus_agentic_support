from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.app import app
from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.chat_requests import PreparedRequest
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import Identity, SupportRequest


def test_completed_request_is_replayed(
    monkeypatch,
) -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    record = SupportRequest(
        request_id="R1",
        conversation_id="C1",
        user_id="alice",
        idempotency_key="chat-1",
        request_hash="hash",
        state="completed",
        attempt=1,
        response_text="Saved answer",
    )

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield AsyncMock(spec=AsyncSession)

    monkeypatch.setattr(
        "nimbusdesk_support.chat_api.prepare_request",
        AsyncMock(
            return_value=PreparedRequest(
                record=record,
                replay=True,
            )
        ),
    )
    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.post(
                "/v1/conversations/C1/messages",
                json={"text": "Hello"},
                headers={
                    "Idempotency-Key": "chat-1",
                    "Authorization": "Bearer test-token",
                },
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "text/event-stream"
    )
    assert "event: delta" in response.text
    assert "Saved answer" in response.text
    assert '"replay": true' in response.text
    assert "event: completed" in response.text

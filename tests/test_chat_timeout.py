import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from nimbusdesk_support import chat_api
from nimbusdesk_support.chat_requests import PreparedRequest
from nimbusdesk_support.models import Identity, SupportRequest


@pytest.mark.asyncio
async def test_chat_deadline_stops_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow_generation(*args, **kwargs):
        yield chat_api.sse_event(
            "request_started",
            {"request_id": "R1"},
        )
        await asyncio.sleep(10)

    timeout_marker = AsyncMock()
    monkeypatch.setattr(
        chat_api,
        "_stream_prepared_request",
        slow_generation,
    )
    monkeypatch.setattr(
        chat_api,
        "mark_request_timeout",
        timeout_marker,
    )
    monkeypatch.setattr(
        chat_api,
        "get_settings",
        lambda: SimpleNamespace(
            chat_request_timeout_seconds=0.01,
        ),
    )

    request = SupportRequest(
        request_id="R1",
        conversation_id="C1",
        user_id="alice",
        idempotency_key="key",
        request_hash="hash",
        state="running",
        attempt=1,
    )
    prepared = PreparedRequest(record=request, replay=False)
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )

    events = [
        event
        async for event in chat_api.stream_prepared_request(
            prepared,
            identity,
            "Test",
            MagicMock(),
        )
    ]

    assert any(
        '"code": "request_timeout"' in event
        for event in events
    )
    timeout_marker.assert_awaited_once()


@pytest.mark.asyncio
async def test_disconnect_cancels_running_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cancelled = asyncio.Event()

    async def slow_generation(*args, **kwargs):
        try:
            yield chat_api.sse_event(
                "request_started",
                {"request_id": "R1"},
            )
            await asyncio.sleep(10)
        finally:
            cancelled.set()

    class DisconnectRequest:
        async def receive(self) -> dict[str, str]:
            await asyncio.sleep(0.01)
            return {"type": "http.disconnect"}

    monkeypatch.setattr(
        chat_api,
        "_stream_prepared_request",
        slow_generation,
    )
    monkeypatch.setattr(
        chat_api,
        "get_settings",
        lambda: SimpleNamespace(
            chat_request_timeout_seconds=1,
        ),
    )

    request = SupportRequest(
        request_id="R1",
        conversation_id="C1",
        user_id="alice",
        idempotency_key="key",
        request_hash="hash",
        state="running",
        attempt=1,
    )
    prepared = PreparedRequest(record=request, replay=False)
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )

    events = [
        event
        async for event in chat_api.stream_prepared_request(
            prepared,
            identity,
            "Test",
            MagicMock(),
            http_request=DisconnectRequest(),
        )
    ]

    assert events
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_disconnect_does_not_overwrite_timeout_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = SupportRequest(
        request_id="R-timeout", conversation_id="C1", user_id="alice",
        idempotency_key="key", request_hash="hash",
        state="limit_exceeded", error_code="request_timeout", attempt=1,
    )

    class FakeSession:
        async def get(self, model, request_id):
            return record

        async def commit(self):
            raise AssertionError("Timed-out request must not be overwritten")

    class SessionContext:
        async def __aenter__(self):
            return FakeSession()

        async def __aexit__(self, *args):
            return None

    monkeypatch.setattr(chat_api, "session_factory", lambda: SessionContext())
    await chat_api.finalize_request(
        record.request_id, record.conversation_id, "cancelled", "partial",
        "client_disconnected", {}, started=0.0, ttft_ms=None, trace_id="trace",
    )
    assert record.state == "limit_exceeded"
    assert record.error_code == "request_timeout"

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.chat_requests import (
    prepare_request,
    request_fingerprint,
)
from nimbusdesk_support.models import (
    Conversation,
    Identity,
    SupportRequest,
)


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


def make_conversation() -> Conversation:
    return Conversation(
        conversation_id="C1",
        user_id="alice",
    )


def make_existing(state: str) -> SupportRequest:
    identity = make_identity()
    return SupportRequest(
        request_id="R1",
        conversation_id="C1",
        user_id="alice",
        idempotency_key="request-1",
        request_hash=request_fingerprint(
            identity,
            "C1",
            "Hello",
        ),
        state=state,
        attempt=1,
        response_text="Saved response" if state == "completed" else "Partial",
    )


@pytest.mark.asyncio
async def test_new_request_creates_request_and_user_message() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(make_conversation()),
        result_with(None),
        result_with(None),
    ]

    prepared = await prepare_request(
        session,
        make_identity(),
        "C1",
        "Hello",
        "request-1",
    )

    assert prepared.replay is False
    assert prepared.record.state == "running"
    assert prepared.record.attempt == 1
    assert session.add.call_count == 2
    session.flush.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_completed_request_replays_saved_response() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(make_conversation()),
        result_with(make_existing("completed")),
    ]

    prepared = await prepare_request(
        session,
        make_identity(),
        "C1",
        "Hello",
        "request-1",
    )

    assert prepared.replay is True
    assert prepared.record.response_text == "Saved response"
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_same_key_with_different_content_is_rejected() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(make_conversation()),
        result_with(make_existing("completed")),
    ]

    with pytest.raises(HTTPException) as error:
        await prepare_request(
            session,
            make_identity(),
            "C1",
            "Changed",
            "request-1",
        )

    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_running_request_blocks_same_conversation() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(make_conversation()),
        result_with(None),
        result_with(make_existing("running")),
    ]

    with pytest.raises(HTTPException) as error:
        await prepare_request(
            session,
            make_identity(),
            "C1",
            "Another request",
            "request-2",
        )

    assert error.value.status_code == 409
    session.add_all.assert_not_called()


@pytest.mark.asyncio
async def test_failed_request_can_be_retried_without_duplicate() -> None:
    existing = make_existing("failed")
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(make_conversation()),
        result_with(existing),
        result_with(None),
    ]

    prepared = await prepare_request(
        session,
        make_identity(),
        "C1",
        "Hello",
        "request-1",
    )

    assert prepared.replay is False
    assert existing.attempt == 2
    assert existing.state == "running"
    assert existing.response_text is None
    session.add_all.assert_not_called()
    session.commit.assert_awaited_once()

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select

from nimbusdesk_support.experiment import get_experiment_config
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.models import (
    Conversation,
    Identity,
    Message,
    SupportRequest,
)


@dataclass(frozen=True)
class PreparedRequest:
    record: SupportRequest
    replay: bool


def request_fingerprint(
    identity: Identity,
    conversation_id: str,
    text: str,
) -> str:
    content = {
        "user_id": identity.user_id,
        "conversation_id": conversation_id,
        "text": text.strip(),
    }
    serialized = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


async def prepare_request(
    session: AsyncSession,
    identity: Identity,
    conversation_id: str,
    text: str,
    idempotency_key: str,
) -> PreparedRequest:
    normalized_text = text.strip()
    if not normalized_text:
        raise HTTPException(
            status_code=422,
            detail="Message text must not be empty",
        )

    conversation = (
        await session.execute(
            select(Conversation)
            .where(
                Conversation.conversation_id == conversation_id,
                Conversation.user_id == identity.user_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    request_hash = request_fingerprint(
        identity,
        conversation_id,
        normalized_text,
    )
    existing = (
        await session.execute(
            select(SupportRequest).where(
                SupportRequest.user_id == identity.user_id,
                SupportRequest.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=409,
                detail="Idempotency key was used with different content",
            )

        if existing.state == "running":
            raise HTTPException(
                status_code=409,
                detail="Request is already running",
            )

        if existing.state == "completed":
            if existing.response_text is None:
                raise HTTPException(
                    status_code=500,
                    detail="Completed response is unavailable",
                )
            return PreparedRequest(record=existing, replay=True)

    running = (
        await session.execute(
            select(SupportRequest)
            .where(
                SupportRequest.conversation_id == conversation_id,
                SupportRequest.state == "running",
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    if running is not None:
        raise HTTPException(
            status_code=409,
            detail="Conversation already has a running request",
        )

    if existing is not None:
        existing.state = "running"
        existing.attempt += 1
        existing.response_text = None
        existing.error_code = None
        existing.trace_id = None
        existing.llm_calls = 0
        existing.llm_retries = 0
        existing.tool_calls = 0
        existing.input_tokens = 0
        existing.output_tokens = 0
        existing.ttft_ms = None
        existing.duration_ms = None
        existing.completed_at = None
        await session.commit()
        return PreparedRequest(record=existing, replay=False)

    request = SupportRequest(
        request_id=f"R{uuid.uuid4().hex}",
        conversation_id=conversation_id,
        user_id=identity.user_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        state="running",
        attempt=1,
        response_text=None,
        config_version=get_experiment_config().name,
    )
    user_message = Message(
        message_id=f"U{uuid.uuid4().hex}",
        conversation_id=conversation_id,
        request_id=request.request_id,
        role="user",
        content=normalized_text,
    )
    session.add(request)
    await session.flush()
    session.add(user_message)
    await session.commit()

    return PreparedRequest(record=request, replay=False)

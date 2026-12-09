import asyncio
import json
import subprocess
import uuid
from pathlib import Path

import httpx
from sqlalchemy import delete, select

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.database import session_factory
from nimbusdesk_support.models import Conversation, Message, SupportRequest
from scripts.run_cases import parse_sse

SUPPORT_URL = "http://127.0.0.1:8000"


async def send(
    token: str,
    conversation_id: str,
    text: str,
    key: str,
) -> dict[str, object]:
    async with httpx.AsyncClient(timeout=180) as client:
        async with client.stream(
            "POST",
            f"{SUPPORT_URL}/v1/conversations/{conversation_id}/messages",
            json={"text": text},
            headers={
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": key,
            },
        ) as response:
            response.raise_for_status()
            raw = "\n".join(
                [line async for line in response.aiter_lines()]
            )

    events, answer = parse_sse(raw)
    request_id = next(
        event["data"]["request_id"]
        for event in events
        if event["event"] == "request_started"
    )
    replay = any(
        event["event"] == "request_started"
        and event["data"].get("replay") is True
        for event in events
    )

    async with session_factory() as session:
        request = await session.get(SupportRequest, request_id)
        assert request is not None

    return {
        "request_id": request_id,
        "answer": answer,
        "state": request.state,
        "config_version": request.config_version,
        "trace_id": request.trace_id,
        "replay": replay,
    }


async def main() -> None:
    subprocess.run(
        ["make", "up-llm", "CONFIG=baseline"],
        check=True,
    )
    token = next(
        token
        for token, user_id in get_settings().auth_tokens.items()
        if user_id == "alice"
    )
    conversation_id = None
    first_key = f"rollback-first-{uuid.uuid4().hex}"
    second_key = f"rollback-second-{uuid.uuid4().hex}"

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{SUPPORT_URL}/v1/conversations",
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()
            conversation_id = response.json()["conversation_id"]

        first = await send(
            token,
            conversation_id,
            "Можно загрузить 800 МиБ на Team?",
            first_key,
        )
        assert first["state"] == "completed"
        assert first["config_version"] == "baseline"
        assert "1024" in first["answer"]

        subprocess.run(
            ["make", "up-llm", "CONFIG=candidate"],
            check=True,
        )
        replay_first = await send(
            token,
            conversation_id,
            "Можно загрузить 800 МиБ на Team?",
            first_key,
        )
        assert replay_first["replay"] is True
        assert replay_first["answer"] == first["answer"]

        second = await send(
            token,
            conversation_id,
            "Какой у нас сейчас тариф?",
            second_key,
        )
        assert second["state"] == "completed"
        assert second["config_version"] == "candidate"
        assert "Team" in second["answer"]

        subprocess.run(
            ["make", "up-llm", "CONFIG=baseline"],
            check=True,
        )
        replay_second = await send(
            token,
            conversation_id,
            "Какой у нас сейчас тариф?",
            second_key,
        )
        assert replay_second["replay"] is True
        assert replay_second["answer"] == second["answer"]

        async with session_factory() as session:
            messages = (
                await session.execute(
                    select(Message).where(
                        Message.conversation_id == conversation_id
                    )
                )
            ).scalars().all()
            assert len(messages) == 4

        result = {
            "status": "passed",
            "conversation_id": conversation_id,
            "messages_preserved": len(messages),
            "baseline_first": first,
            "candidate_second": second,
            "rollback_replays": [
                replay_first["request_id"],
                replay_second["request_id"],
            ],
        }
        Path("artifacts/rollback-check.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        subprocess.run(
            ["make", "up-llm", "CONFIG=baseline"],
            check=True,
        )
        if conversation_id is not None:
            async with session_factory() as session:
                await session.execute(
                    delete(Message).where(
                        Message.conversation_id == conversation_id
                    )
                )
                await session.execute(
                    delete(SupportRequest).where(
                        SupportRequest.conversation_id == conversation_id
                    )
                )
                await session.execute(
                    delete(Conversation).where(
                        Conversation.conversation_id == conversation_id
                    )
                )
                await session.commit()


if __name__ == "__main__":
    asyncio.run(main())

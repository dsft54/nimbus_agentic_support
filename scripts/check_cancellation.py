import asyncio
import json
import time
from pathlib import Path

import httpx
from sqlalchemy import delete

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.database import session_factory
from nimbusdesk_support.models import Conversation, Message, SupportRequest
from scripts.export_trace import export_trace


SUPPORT_URL = "http://127.0.0.1:8000"
TRACE_OUTPUT = Path("artifacts/traces/cancelled.json")
RESULT_OUTPUT = Path("artifacts/cancel-check.json")


async def main() -> None:
    token = next(
        token
        for token, user_id in get_settings().auth_tokens.items()
        if user_id == "alice"
    )
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = None
    request_id = None
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{SUPPORT_URL}/v1/conversations",
                headers=headers,
            )
            response.raise_for_status()
            conversation_id = response.json()["conversation_id"]

            current_event = None
            async with client.stream(
                "POST",
                f"{SUPPORT_URL}/v1/conversations/{conversation_id}/messages",
                json={
                    "text": "Дай очень подробный ответ по лимитам Team"
                },
                headers={
                    **headers,
                    "Idempotency-Key": f"cancel-check-{time.time_ns()}",
                },
            ) as stream_response:
                stream_response.raise_for_status()
                async for line in stream_response.aiter_lines():
                    if line.startswith("event: "):
                        current_event = line.removeprefix("event: ")
                    elif line.startswith("data: ") and current_event:
                        data = json.loads(line.removeprefix("data: "))
                        if current_event == "request_started":
                            request_id = data["request_id"]
                        if current_event == "delta" and data.get("text"):
                            break
                        current_event = None

        assert request_id is not None, "No request_id before disconnect"
        request = None
        for _ in range(60):
            async with session_factory() as session:
                request = await session.get(SupportRequest, request_id)
                if request is not None and request.state == "cancelled":
                    break
            await asyncio.sleep(0.5)
        assert request is not None and request.state == "cancelled", (
            f"Cancellation was not persisted: {request}"
        )
        assert request.error_code == "client_disconnected"
        assert request.trace_id is not None

        trace_result = await export_trace(
            request.trace_id,
            TRACE_OUTPUT,
            {"chat.request", "llm.chat"},
        )
        result = {
            "status": "passed",
            "request_id": request_id,
            "state": request.state,
            "error_code": request.error_code,
            "trace": trace_result,
        }
        RESULT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        RESULT_OUTPUT.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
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

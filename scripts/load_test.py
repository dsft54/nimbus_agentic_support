import argparse
import asyncio
import json
import math
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import delete

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.database import session_factory
from nimbusdesk_support.experiment import get_experiment_config
from nimbusdesk_support.models import (
    Conversation,
    Message,
    SupportRequest,
    TicketProposal,
)

SUPPORT_URL = "http://127.0.0.1:8000"
QUESTIONS = [
    "Можно загрузить 800 МиБ на Team?",
    "Сколько дней хранится корзина на Team?",
    "Какой у моей организации сейчас тариф?",
    "Есть ли сейчас проблема с загрузкой у нас?",
    "Что означает Team: 30 версий или 30 дней?",
    "Поддерживает ли Team SAML SSO?",
    "Проверь статус моего обращения T100.",
    "Можно ли создать публичную ссылку в нашей организации?",
    "Когда повторять запрос после 429 и Retry-After 9?",
    "Что делать при медленной загрузке файла?",
]


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return ordered[lower] + fraction * (
        ordered[upper] - ordered[lower]
    )


async def collect_sse(
    lines,
    started: float,
) -> tuple[list[dict[str, object]], str, str | None, float | None]:
    events = []
    answer_parts = []
    request_id = None
    ttft_ms = None
    current_event = None

    async for line in lines:
        if line.startswith("event: "):
            current_event = line.removeprefix("event: ")
            continue
        if not line.startswith("data: ") or current_event is None:
            continue

        data = json.loads(line.removeprefix("data: "))
        events.append({"event": current_event, "data": data})
        if current_event == "delta":
            answer_parts.append(data["text"])
            if ttft_ms is None and data["text"]:
                # Measure while the stream is arriving, not after buffering.
                ttft_ms = (time.perf_counter() - started) * 1000
        elif current_event == "request_started":
            request_id = data["request_id"]
        current_event = None

    return events, "".join(answer_parts), request_id, ttft_ms


async def run_request(
    client: httpx.AsyncClient,
    token: str,
    question: str,
    semaphore: asyncio.Semaphore,
    conversation_ids: list[str],
) -> dict[str, object]:
    async with semaphore:
        conversation = await client.post(
            f"{SUPPORT_URL}/v1/conversations",
            headers={"Authorization": f"Bearer {token}"},
        )
        conversation.raise_for_status()
        conversation_id = conversation.json()["conversation_id"]
        conversation_ids.append(conversation_id)

        started = time.perf_counter()
        ttft = None
        request_id = None

        try:
            async with client.stream(
                "POST",
                f"{SUPPORT_URL}/v1/conversations/{conversation_id}/messages",
                json={"text": question},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Idempotency-Key": f"load-{uuid.uuid4().hex}",
                },
            ) as response:
                response.raise_for_status()
                events, answer, request_id, ttft = await collect_sse(
                    response.aiter_lines(),
                    started,
                )

            success = any(
                event["event"] == "completed"
                for event in events
            )
            error = None if success else "incomplete_or_error_event"
        except Exception as exception:
            success = False
            answer = ""
            error = f"{type(exception).__name__}: {exception}"

        duration = (time.perf_counter() - started) * 1000
        result = {
            "request_id": request_id,
            "question": question,
            "success": success,
            "error": error,
            "ttft_ms": ttft,
            "duration_ms": duration,
        }

        if request_id is not None:
            async with session_factory() as session:
                request = await session.get(
                    SupportRequest,
                    request_id,
                )
                if request is not None:
                    result.update(
                        {
                            "state": request.state,
                            "config_version": request.config_version,
                            "trace_id": request.trace_id,
                            "llm_calls": request.llm_calls,
                            "llm_retries": request.llm_retries,
                            "tool_calls": request.tool_calls,
                            "input_tokens": request.input_tokens,
                            "output_tokens": request.output_tokens,
                        }
                    )

        return result


async def cleanup(conversation_ids: list[str]) -> None:
    if not conversation_ids:
        return
    async with session_factory() as session:
        await session.execute(
            delete(Message).where(
                Message.conversation_id.in_(conversation_ids)
            )
        )
        await session.execute(
            delete(SupportRequest).where(
                SupportRequest.conversation_id.in_(conversation_ids)
            )
        )
        await session.execute(
            delete(TicketProposal).where(
                TicketProposal.conversation_id.in_(conversation_ids)
            )
        )
        await session.execute(
            delete(Conversation).where(
                Conversation.conversation_id.in_(conversation_ids)
            )
        )
        await session.commit()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, required=True)
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--output-prefix", required=True)
    arguments = parser.parse_args()

    token = next(
        token
        for token, user_id in get_settings().auth_tokens.items()
        if user_id == "alice"
    )
    conversation_ids = []

    try:
        async with httpx.AsyncClient(timeout=180) as client:
            for index in range(arguments.warmup):
                await run_request(
                    client,
                    token,
                    QUESTIONS[index % len(QUESTIONS)],
                    asyncio.Semaphore(1),
                    conversation_ids,
                )

            semaphore = asyncio.Semaphore(arguments.concurrency)
            started = time.perf_counter()
            results = await asyncio.gather(
                *[
                    run_request(
                        client,
                        token,
                        QUESTIONS[index % len(QUESTIONS)],
                        semaphore,
                        conversation_ids,
                    )
                    for index in range(arguments.count)
                ]
            )
            wall_seconds = time.perf_counter() - started

        successes = [result for result in results if result["success"]]
        ttfts = [
            result["ttft_ms"]
            for result in successes
            if result["ttft_ms"] is not None
        ]
        durations = [result["duration_ms"] for result in results]
        summary = {
            "measured_at": datetime.now(UTC).isoformat(),
            "config": get_experiment_config().name,
            "concurrency": arguments.concurrency,
            "count": len(results),
            "warmup": arguments.warmup,
            "success": len(successes),
            "errors": len(results) - len(successes),
            "cancelled": sum(
                result.get("state") == "cancelled" for result in results
            ),
            "llm_retries": sum(
                result.get("llm_retries", 0) for result in results
            ),
            "wall_seconds": wall_seconds,
            "throughput_rps": (
                len(results) / wall_seconds if wall_seconds else 0
            ),
            "ttft_p50_ms": percentile(ttfts, 0.50),
            "ttft_p95_ms": percentile(ttfts, 0.95),
            "duration_p50_ms": percentile(durations, 0.50),
            "duration_p95_ms": percentile(durations, 0.95),
            "input_tokens": sum(
                result.get("input_tokens", 0) for result in results
            ),
            "output_tokens": sum(
                result.get("output_tokens", 0) for result in results
            ),
            "input_tokens_per_success": (
                sum(
                    result.get("input_tokens", 0)
                    for result in successes
                )
                / len(successes)
                if successes
                else None
            ),
            "output_tokens_per_success": (
                sum(
                    result.get("output_tokens", 0)
                    for result in successes
                )
                / len(successes)
                if successes
                else None
            ),
            "p95_note": "30 requests is a small sample; p95 is approximate",
        }

        prefix = Path(arguments.output_prefix)
        prefix.parent.mkdir(parents=True, exist_ok=True)
        prefix.with_suffix(".json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        prefix.with_suffix(".jsonl").write_text(
            "\n".join(
                json.dumps(result, ensure_ascii=False)
                for result in results
            )
            + "\n",
            encoding="utf-8",
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        await cleanup(conversation_ids)


if __name__ == "__main__":
    asyncio.run(main())

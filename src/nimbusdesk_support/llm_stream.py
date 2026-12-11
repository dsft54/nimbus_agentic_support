import json
import re
import time
from collections.abc import AsyncIterator
from contextlib import contextmanager

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam
from opentelemetry import trace

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.llm_client import get_llm_client
from nimbusdesk_support.llm_retry import with_llm_retries


tracer = trace.get_tracer(__name__)


def safe_context_snapshot(
    messages: list[ChatCompletionMessageParam],
) -> str:
    serialized = json.dumps(messages, ensure_ascii=False, default=str)
    serialized = re.sub(
        r"(?i)bearer\s+[A-Za-z0-9._~-]+",
        "Bearer [REDACTED]",
        serialized,
    )
    serialized = re.sub(
        r"sk-[A-Za-z0-9_-]{8,}",
        "[REDACTED_API_KEY]",
        serialized,
    )
    return serialized[:16_000]


@contextmanager
def manual_llm_span():
    span = tracer.start_span("llm.chat")
    try:
        yield span
    finally:
        span.end()


async def stream_chat_completion(
    messages: list[ChatCompletionMessageParam],
    prompt_version: str = "support-v1",
    client: AsyncOpenAI | None = None,
    metrics: dict[str, int] | None = None,
) -> AsyncIterator[str]:
    settings = get_settings()
    active_client = client or get_llm_client()

    with manual_llm_span() as span:
        started = time.perf_counter()
        content_chunks = 0
        completed = False
        span.set_attributes(
            {
                "nimbusdesk.llm.model": settings.llm_model,
                "nimbusdesk.llm.prompt_version": prompt_version,
                "nimbusdesk.llm.temperature": settings.llm_temperature,
                "nimbusdesk.llm.max_output_tokens": (
                    settings.llm_max_output_tokens
                ),
                "nimbusdesk.llm.cost_status": "local_not_metered",
                "nimbusdesk.llm.context": safe_context_snapshot(messages),
            }
        )

        try:
            stream = await with_llm_retries(
                lambda: active_client.chat.completions.create(
                    model=settings.llm_model,
                    messages=messages,
                    temperature=settings.llm_temperature,
                    max_tokens=settings.llm_max_output_tokens,
                    stream=True,
                    stream_options={"include_usage": True},
                ),
                metrics=metrics,
            )

            async for chunk in stream:
                if chunk.usage is not None:
                    span.set_attributes(
                        {
                            "nimbusdesk.llm.input_tokens": (
                                chunk.usage.prompt_tokens
                            ),
                            "nimbusdesk.llm.output_tokens": (
                                chunk.usage.completion_tokens
                            ),
                        }
                    )
                    if metrics is not None:
                        metrics["input_tokens"] = (
                            metrics.get("input_tokens", 0)
                            + chunk.usage.prompt_tokens
                        )
                        metrics["output_tokens"] = (
                            metrics.get("output_tokens", 0)
                            + chunk.usage.completion_tokens
                        )

                if not chunk.choices:
                    continue

                content = chunk.choices[0].delta.content
                if not content:
                    continue

                if content_chunks == 0:
                    span.set_attribute(
                        "nimbusdesk.llm.ttft_ms",
                        (time.perf_counter() - started) * 1000,
                    )

                content_chunks += 1
                yield content

            completed = True
        finally:
            span.set_attributes(
                {
                    "nimbusdesk.llm.completed": completed,
                    "nimbusdesk.llm.content_chunks": content_chunks,
                    "nimbusdesk.llm.duration_ms": (
                        time.perf_counter() - started
                    )
                    * 1000,
                }
            )

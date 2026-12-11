import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
)
from opentelemetry import trace

from nimbusdesk_support.config import get_settings

T = TypeVar("T")
tracer = trace.get_tracer(__name__)


async def with_llm_retries(
    operation: Callable[[], Awaitable[T]],
    metrics: dict[str, int] | None = None,
) -> T:
    settings = get_settings()

    for attempt in range(settings.llm_max_retries + 1):
        try:
            return await operation()
        except (APITimeoutError, APIConnectionError):
            if attempt >= settings.llm_max_retries:
                raise
            reason = "connection_or_timeout"
        except APIStatusError as error:
            if (
                error.status_code != 429
                and error.status_code < 500
            ):
                raise
            if attempt >= settings.llm_max_retries:
                raise
            reason = f"http_{error.status_code}"

        if metrics is not None:
            metrics["llm_retries"] = metrics.get("llm_retries", 0) + 1

        delay = min(
            settings.llm_retry_max_seconds,
            settings.llm_retry_base_seconds * (2**attempt),
        )
        delay += random.uniform(
            0,
            settings.llm_retry_base_seconds,
        )

        with tracer.start_as_current_span("llm.retry") as span:
            span.set_attributes(
                {
                    "nimbusdesk.llm.retry_attempt": attempt + 1,
                    "nimbusdesk.llm.retry_reason": reason,
                    "nimbusdesk.llm.retry_delay_seconds": delay,
                }
            )

        await asyncio.sleep(delay)

    raise RuntimeError("Unreachable retry state")

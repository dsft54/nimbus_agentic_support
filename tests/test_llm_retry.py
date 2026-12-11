from unittest.mock import AsyncMock

import httpx
import pytest
from openai import APIStatusError, APITimeoutError

from nimbusdesk_support import llm_retry


def status_error(status_code: int) -> APIStatusError:
    request = httpx.Request("POST", "http://llm.test/chat")
    return APIStatusError(
        "Model error",
        response=httpx.Response(
            status_code,
            request=request,
        ),
        body=None,
    )


@pytest.mark.asyncio
async def test_429_is_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr(llm_retry.asyncio, "sleep", sleep)
    calls = 0

    async def operation() -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise status_error(429)
        return "ok"

    metrics = {}
    result = await llm_retry.with_llm_retries(operation, metrics=metrics)

    assert result == "ok"
    assert calls == 2
    assert metrics["llm_retries"] == 1
    sleep.assert_awaited_once()


@pytest.mark.asyncio
async def test_400_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr(llm_retry.asyncio, "sleep", sleep)
    calls = 0

    async def operation() -> None:
        nonlocal calls
        calls += 1
        raise status_error(400)

    with pytest.raises(APIStatusError):
        await llm_retry.with_llm_retries(operation)

    assert calls == 1
    sleep.assert_not_called()


@pytest.mark.asyncio
async def test_timeout_retry_limit_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr(llm_retry.asyncio, "sleep", sleep)
    calls = 0
    request = httpx.Request("POST", "http://llm.test/chat")

    async def operation() -> None:
        nonlocal calls
        calls += 1
        raise APITimeoutError(request)

    with pytest.raises(APITimeoutError):
        await llm_retry.with_llm_retries(operation)

    assert calls == 3
    assert sleep.await_count == 2

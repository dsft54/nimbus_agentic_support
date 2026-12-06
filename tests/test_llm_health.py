from collections.abc import AsyncIterator
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient
from openai import APIConnectionError, AsyncOpenAI

from nimbusdesk_support.app import app
from nimbusdesk_support.llm_client import get_llm_client


def call_llm_health(client: AsyncMock) -> int:
    async def fake_client() -> AsyncIterator[AsyncOpenAI]:
        yield client

    app.dependency_overrides[get_llm_client] = fake_client
    try:
        with TestClient(app) as http_client:
            response = http_client.get("/health/llm")
    finally:
        app.dependency_overrides.clear()

    return response.status_code


def test_llm_health_available() -> None:
    client = AsyncMock(spec=AsyncOpenAI)
    client.models.list = AsyncMock(
        return_value=SimpleNamespace(
            data=[SimpleNamespace(id="qwen2.5-7b-instruct")]
        )
    )

    assert call_llm_health(client) == 200


def test_llm_health_unavailable() -> None:
    request = httpx.Request(
        "GET",
        "http://localhost:8001/v1/models",
    )
    client = AsyncMock(spec=AsyncOpenAI)
    client.models.list = AsyncMock(
        side_effect=APIConnectionError(request=request)
    )

    assert call_llm_health(client) == 503

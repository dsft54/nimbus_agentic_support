from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from openai import AsyncOpenAI

from nimbusdesk_support.llm_stream import stream_chat_completion


def content_chunk(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(content=text),
            )
        ],
        usage=None,
    )


@pytest.mark.asyncio
async def test_stream_yields_only_content() -> None:
    async def fake_stream():
        yield content_chunk("Привет")
        yield SimpleNamespace(choices=[], usage=None)
        yield content_chunk("!")
        yield SimpleNamespace(
            choices=[],
            usage=SimpleNamespace(
                prompt_tokens=10,
                completion_tokens=2,
            ),
        )

    client = MagicMock(spec=AsyncOpenAI)
    client.chat.completions.create = AsyncMock(
        return_value=fake_stream()
    )

    fragments = [
        fragment
        async for fragment in stream_chat_completion(
            [{"role": "user", "content": "Test"}],
            client=client,
        )
    ]

    assert fragments == ["Привет", "!"]
    arguments = client.chat.completions.create.await_args.kwargs
    assert arguments["stream"] is True
    assert arguments["stream_options"] == {"include_usage": True}
    assert arguments["max_tokens"] == 512

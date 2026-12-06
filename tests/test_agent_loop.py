from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from openai import AsyncOpenAI

from nimbusdesk_support.agent_loop import (
    AgentLimitExceeded,
    run_agent_steps,
)


def response_with_tool_call(
    name: str = "get_account",
    arguments: str = "{}",
) -> SimpleNamespace:
    tool_call = SimpleNamespace(
        id="call-1",
        type="function",
        function=SimpleNamespace(
            name=name,
            arguments=arguments,
        ),
        model_dump=lambda: {
            "id": "call-1",
            "type": "function",
            "function": {
                "name": name,
                "arguments": arguments,
            },
        },
    )
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[tool_call],
                )
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=1,
        ),
    )


def response_without_tools() -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Team",
                    tool_calls=None,
                )
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=20,
            completion_tokens=1,
        ),
    )


def make_client(responses: list[SimpleNamespace]) -> MagicMock:
    client = MagicMock(spec=AsyncOpenAI)
    client.chat.completions.create = AsyncMock(
        side_effect=responses
    )
    return client


@pytest.mark.asyncio
async def test_agent_stops_without_tools() -> None:
    client = make_client([response_without_tools()])
    executor = MagicMock()
    metrics = {}

    await run_agent_steps(
        [{"role": "user", "content": "Test"}],
        executor,
        metrics,
        client=client,
    )

    assert metrics["llm_calls"] == 1
    assert "tool_calls" not in metrics
    executor.execute.assert_not_called()


@pytest.mark.asyncio
async def test_agent_appends_tool_result() -> None:
    client = make_client(
        [response_with_tool_call(), response_without_tools()]
    )
    executor = MagicMock()
    executor.execute = AsyncMock(return_value={"plan": "Team"})
    metrics = {}

    messages = await run_agent_steps(
        [{"role": "user", "content": "Test"}],
        executor,
        metrics,
        client=client,
    )

    assert metrics["llm_calls"] == 2
    assert metrics["tool_calls"] == 1
    assert messages[-1]["role"] == "tool"
    assert "Team" in messages[-1]["content"]


@pytest.mark.asyncio
async def test_repeated_tool_calls_hit_limit() -> None:
    client = make_client(
        [response_with_tool_call() for _ in range(3)]
    )
    executor = MagicMock()
    executor.execute = AsyncMock(return_value={"plan": "Team"})

    with pytest.raises(AgentLimitExceeded):
        await run_agent_steps(
            [{"role": "user", "content": "Test"}],
            executor,
            {},
            client=client,
        )


@pytest.mark.asyncio
async def test_service_status_automatically_includes_account() -> None:
    client = make_client(
        [
            response_with_tool_call(
                name="get_service_status",
                arguments='{"service_id":"upload"}',
            ),
            response_without_tools(),
        ]
    )
    executor = MagicMock()
    executor.execute = AsyncMock(
        side_effect=[
            {"plan": "Team", "region": "eu"},
            {
                "service_id": "upload",
                "region": "eu",
                "status": "degraded",
                "incident_id": "INC-17",
            },
        ]
    )
    metrics = {}

    messages = await run_agent_steps(
        [{"role": "user", "content": "Status?"}],
        executor,
        metrics,
        client=client,
    )

    assert metrics["tool_calls"] == 2
    assert executor.execute.await_args_list[0].args == (
        "get_account",
        "{}",
    )
    assert '"account"' in messages[-1]["content"]
    assert '"service_status"' in messages[-1]["content"]
    assert "INC-17" in messages[-1]["content"]

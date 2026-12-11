import json
import time
from typing import cast

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam
from opentelemetry import trace

from nimbusdesk_support.agent_tools import TOOL_SCHEMAS
from nimbusdesk_support.config import get_settings
from nimbusdesk_support.llm_client import get_llm_client
from nimbusdesk_support.tool_executor import ToolExecutor
from nimbusdesk_support.llm_retry import with_llm_retries

tracer = trace.get_tracer(__name__)


class AgentLimitExceeded(Exception):
    pass


async def run_agent_steps(
    messages: list[ChatCompletionMessageParam],
    executor: ToolExecutor,
    metrics: dict[str, int],
    client: AsyncOpenAI | None = None,
    max_steps: int = 3,
    max_tool_calls: int = 6,
    force_prepare: bool = False,
    force_get_ticket: bool = False,
    prompt_version: str = "support-v1",
) -> list[ChatCompletionMessageParam]:
    settings = get_settings()
    active_client = client or get_llm_client()
    working_messages = list(messages)
    repeated_calls: dict[str, int] = {}
    completed_tools: set[str] = set()

    for step in range(1, max_steps + 1):
        started = time.perf_counter()
        with tracer.start_as_current_span("llm.agent_step") as span:
            span.set_attributes(
                {
                    "nimbusdesk.llm.step": step,
                    "nimbusdesk.llm.model": settings.llm_model,
                    "nimbusdesk.llm.prompt_version": prompt_version,
                    "nimbusdesk.llm.temperature": settings.llm_temperature,
                    "nimbusdesk.llm.max_output_tokens": (
                        settings.llm_max_output_tokens
                    ),
                    "nimbusdesk.llm.cost_status": "local_not_metered",
                    "nimbusdesk.llm.ttft_observable": False,
                }
            )
            if force_prepare and step == 1:
                tool_choice = {
                    "type": "function",
                    "function": {"name": "prepare_ticket"},
                }
            elif force_get_ticket and step == 1:
                tool_choice = {
                    "type": "function",
                    "function": {"name": "get_ticket"},
                }
            else:
                tool_choice = "auto"
            response = await with_llm_retries(
                lambda: active_client.chat.completions.create(
                    model=settings.llm_model,
                    messages=working_messages,
                    tools=TOOL_SCHEMAS,
                    tool_choice=tool_choice,
                    temperature=settings.llm_temperature,
                    max_tokens=settings.llm_max_output_tokens,
                ),
                metrics=metrics,
            )

            if response.usage is not None:
                metrics["input_tokens"] = (
                    metrics.get("input_tokens", 0)
                    + response.usage.prompt_tokens
                )
                metrics["output_tokens"] = (
                    metrics.get("output_tokens", 0)
                    + response.usage.completion_tokens
                )
                span.set_attributes(
                    {
                        "nimbusdesk.llm.input_tokens": (
                            response.usage.prompt_tokens
                        ),
                        "nimbusdesk.llm.output_tokens": (
                            response.usage.completion_tokens
                        ),
                    }
                )

            metrics["llm_calls"] = metrics.get("llm_calls", 0) + 1
            span.set_attribute(
                "nimbusdesk.llm.duration_ms",
                (time.perf_counter() - started) * 1000,
            )
            message = response.choices[0].message

            if not message.tool_calls:
                return working_messages

            working_messages.append(
                cast(
                    ChatCompletionMessageParam,
                    {
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [
                            call.model_dump()
                            for call in message.tool_calls
                        ],
                    },
                )
            )

            for call in message.tool_calls:
                metrics["tool_calls"] = (
                    metrics.get("tool_calls", 0) + 1
                )
                if metrics["tool_calls"] > max_tool_calls:
                    raise AgentLimitExceeded("Tool call budget exceeded")

                name = call.function.name
                arguments = call.function.arguments
                signature = f"{name}:{arguments}"
                repeated_calls[signature] = (
                    repeated_calls.get(signature, 0) + 1
                )
                if repeated_calls[signature] > 2:
                    raise AgentLimitExceeded(
                        "Repeated tool call limit exceeded"
                    )

                if (
                    name == "get_service_status"
                    and "get_account" not in completed_tools
                ):
                    if metrics["tool_calls"] >= max_tool_calls:
                        raise AgentLimitExceeded(
                            "Tool call budget exceeded"
                        )

                    account_result = await executor.execute(
                        "get_account",
                        "{}",
                    )
                    metrics["tool_calls"] += 1
                    completed_tools.add("get_account")

                    result = {
                        "account": account_result,
                        "service_status": await executor.execute(
                            name,
                            arguments,
                        ),
                    }
                else:
                    result = await executor.execute(name, arguments)

                completed_tools.add(name)
                working_messages.append(
                    cast(
                        ChatCompletionMessageParam,
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": json.dumps(
                                result,
                                ensure_ascii=False,
                            ),
                        },
                    )
                )

    raise AgentLimitExceeded("Agent step budget exceeded")

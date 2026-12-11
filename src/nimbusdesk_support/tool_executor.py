import json
import time

import httpx
from opentelemetry import trace
from pydantic import ValidationError
from collections.abc import Awaitable, Callable

from nimbusdesk_support.agent_tools import (
    EmptyToolArguments,
    KnowledgeSearchArguments,
    ServiceStatusArguments,
    TicketArguments,
)
from nimbusdesk_support.ticket_schemas import TicketCreateRequest


tracer = trace.get_tracer(__name__)

ProposalHandler = Callable[
    [TicketCreateRequest],
    Awaitable[dict[str, object]],
]

KnowledgeHandler = Callable[[str], Awaitable[dict[str, object]]]


class ToolExecutor:
    def __init__(
        self,
        client: httpx.AsyncClient,
        bearer_token: str,
        proposal_handler: ProposalHandler | None = None,
        knowledge_handler: KnowledgeHandler | None = None,
    ) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {bearer_token}"}
        self.proposal_handler = proposal_handler
        self.knowledge_handler = knowledge_handler

    async def execute(
        self,
        name: str,
        raw_arguments: str,
    ) -> dict[str, object]:
        started = time.perf_counter()
        with tracer.start_as_current_span("tool.call") as span:
            span.set_attribute("nimbusdesk.tool.name", name)
            span.set_attribute(
                "nimbusdesk.tool.arguments",
                raw_arguments[:2000],
            )

            if name not in {
                "search_knowledge",
                "get_account",
                "get_service_status",
                "get_ticket",
                "prepare_ticket",
            }:
                return self.finish_span(
                    span,
                    started,
                    {"error": "unknown_tool"},
                )

            try:
                arguments = json.loads(raw_arguments)
                if not isinstance(arguments, dict):
                    raise TypeError("Tool arguments must be an object")
                if name == "prepare_ticket":
                    proposal_request = TicketCreateRequest.model_validate(
                        arguments
                    )
                    if self.proposal_handler is None:
                        return self.finish_span(
                            span,
                            started,
                            {"error": "proposal_preparation_unavailable"},
                        )
                    proposal_result = await self.proposal_handler(
                        proposal_request
                    )
                    return self.finish_span(
                        span,
                        started,
                        proposal_result,
                    )
                if name == "search_knowledge":
                    validated_search = KnowledgeSearchArguments.model_validate(
                        arguments
                    )
                    if self.knowledge_handler is None:
                        return self.finish_span(
                            span,
                            started,
                            {"error": "knowledge_search_unavailable"},
                        )
                    search_result = await self.knowledge_handler(
                        validated_search.query
                    )
                    return self.finish_span(
                        span,
                        started,
                        search_result,
                    )
                if name == "get_account":
                    EmptyToolArguments.model_validate(arguments)
                    response = await self.client.get(
                        "/v1/account",
                        headers=self.headers,
                    )
                elif name == "get_service_status":
                    validated = ServiceStatusArguments.model_validate(
                        arguments
                    )
                    response = await self.client.get(
                        f"/v1/services/{validated.service_id}/status",
                        headers=self.headers,
                    )
                else:
                    validated_ticket = TicketArguments.model_validate(
                        arguments
                    )
                    response = await self.client.get(
                        f"/v1/tickets/{validated_ticket.ticket_id}",
                        headers=self.headers,
                    )
            except (
                json.JSONDecodeError,
                ValidationError,
                TypeError,
            ):
                return self.finish_span(
                    span,
                    started,
                    {"error": "invalid_tool_arguments"},
                )
            except httpx.RequestError:
                return self.finish_span(
                    span,
                    started,
                    {"error": "domain_unavailable"},
                )

            if response.status_code >= 400:
                result: dict[str, object] = {
                    "error": "domain_request_failed",
                    "status_code": response.status_code,
                }
            else:
                try:
                    payload = response.json()
                except ValueError:
                    payload = None
                if not isinstance(payload, dict):
                    result = {"error": "invalid_domain_response"}
                else:
                    result = payload

            return self.finish_span(span, started, result)

    @staticmethod
    def finish_span(
        span: trace.Span,
        started: float,
        result: dict[str, object],
    ) -> dict[str, object]:
        span.set_attribute(
            "nimbusdesk.tool.success",
            "error" not in result,
        )
        span.set_attribute(
            "nimbusdesk.tool.duration_ms",
            (time.perf_counter() - started) * 1000,
        )
        span.set_attribute(
            "nimbusdesk.tool.result",
            json.dumps(result, ensure_ascii=False)[:8000],
        )
        return result

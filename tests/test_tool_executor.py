import httpx
import pytest

from nimbusdesk_support.tool_executor import ToolExecutor


def make_executor() -> tuple[ToolExecutor, httpx.AsyncClient]:
    client = httpx.AsyncClient(
        base_url="http://domain.test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={})
        ),
    )
    return ToolExecutor(client, "test-token"), client


@pytest.mark.asyncio
async def test_account_uses_http_api_and_bearer_token() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"tenant_id": "aurora", "plan": "Team"},
        )

    async with httpx.AsyncClient(
        base_url="http://domain.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        executor = ToolExecutor(client, "test-token")
        result = await executor.execute("get_account", "{}")

    assert result["plan"] == "Team"
    assert requests[0].url.path == "/v1/account"
    assert (
        requests[0].headers["Authorization"]
        == "Bearer test-token"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("unknown_tool", "{}"),
        ("get_account", '{"tenant_id":"borealis"}'),
        ("search_knowledge", '{"query":"x","tenant_id":"borealis"}'),
        ("get_service_status", '{"service_id":"billing"}'),
        ("get_ticket", "not-json"),
    ],
)
async def test_invalid_calls_are_controlled_errors(
    name: str,
    arguments: str,
) -> None:
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(500)

    async with httpx.AsyncClient(
        base_url="http://domain.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        executor = ToolExecutor(client, "test-token")
        result = await executor.execute(name, arguments)

    assert "error" in result
    assert requests == []


@pytest.mark.asyncio
async def test_forbidden_ticket_does_not_expose_content() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"detail": "Ticket not found"},
        )

    async with httpx.AsyncClient(
        base_url="http://domain.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        executor = ToolExecutor(client, "test-token")
        result = await executor.execute(
            "get_ticket",
            '{"ticket_id":"T200"}',
        )

    assert result == {
        "error": "domain_request_failed",
        "status_code": 404,
    }


@pytest.mark.asyncio
async def test_prepare_ticket_uses_injected_handler() -> None:
    from unittest.mock import AsyncMock

    from nimbusdesk_support.ticket_schemas import TicketCreateRequest

    handler = AsyncMock(
        return_value={
            "proposal_id": "P1",
            "revision": 1,
            "status": "draft",
        }
    )

    async with httpx.AsyncClient(
        base_url="http://domain.test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500)
        ),
    ) as client:
        executor = ToolExecutor(
            client,
            "test-token",
            proposal_handler=handler,
        )
        result = await executor.execute(
            "prepare_ticket",
            (
                '{"service_id":"upload","subject":"Slow upload",'
                '"description":"Need help","priority":"P2"}'
            ),
        )

    assert result["proposal_id"] == "P1"
    assert isinstance(handler.await_args.args[0], TicketCreateRequest)


@pytest.mark.asyncio
async def test_search_knowledge_uses_injected_trusted_handler() -> None:
    from unittest.mock import AsyncMock

    handler = AsyncMock(
        return_value={"documents": [], "filtered_documents": []}
    )
    executor, client = make_executor()
    executor.knowledge_handler = handler

    result = await executor.execute(
        "search_knowledge",
        '{"query":"срок хранения корзины"}',
    )

    assert result == {"documents": [], "filtered_documents": []}
    handler.assert_awaited_once_with("срок хранения корзины")
    await client.aclose()

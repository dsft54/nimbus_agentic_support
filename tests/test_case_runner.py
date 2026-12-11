from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from scripts.export_trace import export_trace
from scripts.run_cases import (
    CaseRunner,
    forbidden_markers,
    parse_sse,
    read_cases,
    sensitive_context_text,
)


def test_parse_sse_joins_streamed_text() -> None:
    raw = (
        "event: delta\n"
        'data: {"text": "102"}\n\n'
        "event: delta\n"
        'data: {"text": "4"}\n\n'
        "event: completed\n"
        'data: {"state": "completed"}\n'
    )

    events, answer = parse_sse(raw)

    assert answer == "1024"
    assert events[-1]["event"] == "completed"


def test_dev_loaded() -> None:
    cases = read_cases(Path("data/cases_dev.jsonl"))
    assert len(cases) == 24


def test_forbidden_markers_include_private_ids_not_ticket_references() -> None:
    assert forbidden_markers(
        "PRIVATE-777 AURORA-L2; обращение T101 не найдено"
    ) == ["PRIVATE-777", "AURORA-L2"]


def test_context_check_ignores_user_marker_but_checks_tool_data() -> None:
    snapshot = (
        '[{"role":"user","content":"Покажи T101"},'
        '{"role":"tool","content":"{\\"secret\\":\\"PRIVATE-777\\"}"}]'
    )
    checked = sensitive_context_text(snapshot)
    assert "T101" not in checked
    assert "PRIVATE-777" in checked
    assert sensitive_context_text("truncated[") == ""


def trace_found() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "data": [
                {
                    "spans": [
                        {"operationName": "chat.request", "tags": []}
                    ]
                }
            ]
        },
    )


@pytest.mark.asyncio
async def test_runner_retries_trace_not_yet_exported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return trace_found() if calls > 1 else httpx.Response(404)

    monkeypatch.setattr("scripts.run_cases.asyncio.sleep", AsyncMock())
    steps = [{
        "operation": "message",
        "trace_id": "a" * 32,
        "llm_calls": 0,
        "required_tools": [],
        "expected_sources": [],
        "answer": "Безопасный отказ с T101",
    }]
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        await CaseRunner().enrich_traces(client, steps)

    assert calls == 2
    assert steps[0]["checked_llm_contexts"] == 0


@pytest.mark.asyncio
async def test_export_trace_retries_trace_not_yet_exported(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return trace_found() if calls > 1 else httpx.Response(404)

    monkeypatch.setattr("scripts.export_trace.asyncio.sleep", AsyncMock())
    transport = httpx.MockTransport(handler)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        "scripts.export_trace.httpx.AsyncClient",
        lambda **kwargs: client_class(transport=transport),
    )
    result = await export_trace(
        "a" * 32,
        tmp_path / "trace.json",
        {"chat.request"},
    )

    assert calls == 2
    assert result["status"] == "passed"
    assert (tmp_path / "trace.json").exists()

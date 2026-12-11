import pytest
from scripts import load_test
from scripts.load_test import collect_sse, percentile


def test_percentile_interpolates() -> None:
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.95) == pytest.approx(3.85)
    assert percentile([], 0.95) is None


@pytest.mark.asyncio
async def test_ttft_is_recorded_at_first_nonempty_delta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def lines():
        yield "event: request_started"
        yield 'data: {"request_id":"R1"}'
        yield "event: delta"
        yield 'data: {"text":""}'
        yield "event: delta"
        yield 'data: {"text":"Первый токен"}'
        yield "event: delta"
        yield 'data: {"text":" и продолжение"}'
        yield "event: completed"
        yield 'data: {"state":"completed"}'

    monkeypatch.setattr(load_test.time, "perf_counter", lambda: 10.25)
    events, answer, request_id, ttft_ms = await collect_sse(
        lines(), started=10.0
    )

    assert request_id == "R1"
    assert answer == "Первый токен и продолжение"
    assert ttft_ms == pytest.approx(250.0)
    assert events[-1]["event"] == "completed"

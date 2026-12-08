from pathlib import Path

from scripts.run_cases import parse_sse, read_cases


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

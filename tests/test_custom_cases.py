from pathlib import Path

from scripts.run_cases import read_cases


def test_custom_cases_cover_required_categories() -> None:
    cases = read_cases(Path("data/cases_custom.jsonl"))
    assert len(cases) == 12

    for category in ("access", "memory", "retry", "injection"):
        assert sum(
            case["category"] == category
            for case in cases
        ) >= 2

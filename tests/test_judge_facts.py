import pytest

from scripts.judge_facts import parse_json_object


def test_parse_json_object_ignores_surrounding_text() -> None:
    result = parse_json_object(
        'Ответ: {"scores": [1, 0], "explanations": ["ok", "bad"]}'
    )
    assert result["scores"] == [1, 0]


def test_parse_json_rejects_missing_object() -> None:
    with pytest.raises(ValueError):
        parse_json_object("not json")

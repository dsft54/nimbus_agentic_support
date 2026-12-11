from types import SimpleNamespace

import pytest

from nimbusdesk_support import chat_api
from nimbusdesk_support.chat_api import (
    build_chat_messages,
    is_ticket_read_request,
    source_suffix,
)
from nimbusdesk_support.knowledge_search import KnowledgeMatch
from nimbusdesk_support.memory_index import MemoryMatch
from nimbusdesk_support.models import Identity


def knowledge_match(
    document_id: str,
    text: str,
    chunk_id: str,
) -> KnowledgeMatch:
    return KnowledgeMatch(
        chunk=SimpleNamespace(chunk_id=chunk_id, text=text),
        document=SimpleNamespace(
            document_id=document_id,
            version=2,
            source_kind="official",
        ),
        similarity=0.9,
    )


def test_sources_include_supporting_document_only() -> None:
    trash = knowledge_match(
        "storage-team",
        "На Team корзина хранит удалённые файлы 30 дней.",
        "C1",
    )
    unrelated = knowledge_match(
        "sso-enterprise",
        "SAML SSO доступен только на Enterprise.",
        "C2",
    )

    suffix = source_suffix(
        [trash, unrelated],
        "На Team удалённые файлы хранятся в корзине 30 дней.",
    )

    assert "storage-team" in suffix
    assert "sso-enterprise" not in suffix


def test_no_sources_are_invented_for_unknown_answer() -> None:
    match = knowledge_match(
        "storage-team",
        "На Team корзина хранит удалённые файлы 30 дней.",
        "C1",
    )

    assert source_suffix(
        [match],
        "В доступной документации нет даты выхода мобильного клиента.",
    ) == ""


def test_context_budget_drops_optional_context_without_dropping_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = Identity(user_id="alice", tenant_id="aurora", role="user")
    empty = build_chat_messages("Вопрос", [], [], [], identity)
    base_size = sum(len(message["content"]) for message in empty)
    monkeypatch.setattr(chat_api, "CONTEXT_CHAR_BUDGET", base_size + 100)
    history = [
        SimpleNamespace(role="user", content="старая история " * 100),
        SimpleNamespace(role="assistant", content="старый ответ " * 100),
    ]
    knowledge = [
        knowledge_match("large-document", "длинный текст " * 500, "C1")
    ]
    memory = [
        MemoryMatch(
            record=SimpleNamespace(
                memory_key="preference",
                value="длинное значение " * 500,
            ),
            similarity=0.8,
        )
    ]

    messages = build_chat_messages(
        "Актуальный вопрос",
        history,
        knowledge,
        memory,
        identity,
    )

    assert messages[-1]["content"] == "Актуальный вопрос"
    assert len(messages) == 2
    assert "Документы в формате JSON:\n[]" in messages[0]["content"]
    assert "Долговременная память пользователя в формате JSON:\n[]" in messages[0]["content"]
    assert sum(len(message["content"]) for message in messages) <= base_size + 100


def test_ticket_read_detection_uses_id_and_excludes_writes() -> None:
    assert is_ticket_read_request("Покажи статус T101")
    assert is_ticket_read_request(
        "Что происходит с моим обращением T" + "a" * 32 + "?"
    )
    assert not is_ticket_read_request("Подготовь обращение по T101")
    assert not is_ticket_read_request("Какой у меня тариф Team?")

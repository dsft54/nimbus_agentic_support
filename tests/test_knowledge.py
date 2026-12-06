from pathlib import Path

import pytest

from nimbusdesk_support.knowledge import (
    KnowledgeDocumentInput,
    chunk_knowledge_document,
    read_knowledge_jsonl,
)


def make_document(text: str = "Короткий документ") -> KnowledgeDocumentInput:
    return KnowledgeDocumentInput(
        document_id="test_document",
        version=1,
        title="Test",
        text=text,
        scope="public",
        tenant_id=None,
        status="current",
        source_kind="manual",
    )


def test_chunk_ids_are_stable() -> None:
    document = make_document("Повторяющийся текст " * 100)

    first = chunk_knowledge_document(
        document,
        max_chars=100,
        overlap=20,
    )
    second = chunk_knowledge_document(
        document,
        max_chars=100,
        overlap=20,
    )

    assert len(first) > 1
    assert [chunk.chunk_id for chunk in first] == [
        chunk.chunk_id for chunk in second
    ]
    assert len({chunk.chunk_id for chunk in first}) == len(first)
    assert all(len(chunk.text) <= 100 for chunk in first)


def test_document_version_changes_chunk_ids() -> None:
    first = chunk_knowledge_document(make_document())[0]
    second = chunk_knowledge_document(
        make_document().model_copy(update={"version": 2})
    )[0]

    assert first.chunk_id != second.chunk_id


def test_empty_document_is_rejected() -> None:
    with pytest.raises(ValueError, match="empty"):
        chunk_knowledge_document(make_document("   "))


def test_all_supplied_documents_are_read() -> None:
    documents = read_knowledge_jsonl(
        Path("data/knowledge.jsonl")
    )

    assert len(documents) == 27
    assert sum(
        document.status == "current"
        for document in documents
    ) == 22

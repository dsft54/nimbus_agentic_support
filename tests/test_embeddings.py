import pytest

from nimbusdesk_support import embeddings


class FakeVector:
    def tolist(self) -> list[float]:
        return [0.0] * embeddings.EMBEDDING_DIMENSIONS


class FakeModel:
    def __init__(self) -> None:
        self.received_text = ""

    def encode(
        self,
        text: str,
        normalize_embeddings: bool,
        show_progress_bar: bool,
    ) -> FakeVector:
        assert normalize_embeddings is True
        assert show_progress_bar is False
        self.received_text = text
        return FakeVector()


def test_query_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeModel()
    monkeypatch.setattr(
        embeddings,
        "get_embedding_model",
        lambda: model,
    )

    vector = embeddings.embed_query("  Linux  ")

    assert model.received_text == "query: Linux"
    assert len(vector) == embeddings.EMBEDDING_DIMENSIONS


def test_passage_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeModel()
    monkeypatch.setattr(
        embeddings,
        "get_embedding_model",
        lambda: model,
    )

    embeddings.embed_passage("Инструкции для Linux")

    assert model.received_text == "passage: Инструкции для Linux"

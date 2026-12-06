from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.app import app
from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.knowledge_search import KnowledgeMatch
from nimbusdesk_support.models import (
    Identity,
    KnowledgeChunk,
    KnowledgeDocument,
)


def test_knowledge_search_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    document = KnowledgeDocument(
        document_id="upload_limits",
        version=2,
        title="Лимиты",
        text="Полный текст",
        scope="public",
        tenant_id=None,
        status="current",
        source_kind="manual",
        content_hash="hash",
    )
    chunk = KnowledgeChunk(
        document_id="upload_limits",
        version=2,
        chunk_id="C1",
        ordinal=0,
        text="Team: 1024 МиБ",
        content_hash="chunk-hash",
        embedding=[0.0] * 384,
    )

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield AsyncMock(spec=AsyncSession)

    async def fake_search(
        session: AsyncSession,
        current_identity: Identity,
        query: str,
        limit: int,
    ) -> list[KnowledgeMatch]:
        assert current_identity is identity
        assert query == "file limit"
        assert limit == 4
        return [
            KnowledgeMatch(
                chunk=chunk,
                document=document,
                similarity=0.8,
            )
        ]

    monkeypatch.setattr(
        "nimbusdesk_support.knowledge_api.search_knowledge",
        fake_search,
    )
    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get(
                "/v1/knowledge/search",
                params={"query": "file limit"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()[0]["document_id"] == "upload_limits"
    assert response.json()[0]["version"] == 2
    assert response.json()[0]["text"] == "Team: 1024 МиБ"

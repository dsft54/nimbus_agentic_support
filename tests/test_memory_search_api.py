from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.app import app
from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.memory_index import MemoryMatch
from nimbusdesk_support.models import Identity, MemoryRecord


def test_memory_search_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    record = MemoryRecord(
        memory_id="M1",
        user_id="alice",
        memory_key="client_os",
        value="Linux",
        version=1,
        deleted_at=None,
    )

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield AsyncMock(spec=AsyncSession)

    async def fake_search(
        session: AsyncSession,
        user_id: str,
        query: str,
        limit: int,
    ) -> list[MemoryMatch]:
        assert user_id == "alice"
        assert query == "operating system"
        assert limit == 3
        return [MemoryMatch(record=record, similarity=0.9)]

    monkeypatch.setattr(
        "nimbusdesk_support.memory_api.search_memory_records",
        fake_search,
    )
    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get(
                "/v1/memory",
                params={"query": "operating system"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == [
        {
            "memory_id": "M1",
            "memory_key": "client_os",
            "value": "Linux",
            "version": 1,
            "similarity": 0.9,
        }
    ]

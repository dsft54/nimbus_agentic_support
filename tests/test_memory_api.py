import pytest
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.app import app
from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import Identity, MemoryRecord


@pytest.fixture(autouse=True)
def disable_real_memory_indexing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_index_memory(
        session: AsyncSession,
        record: MemoryRecord,
    ) -> None:
        return None

    monkeypatch.setattr(
        "nimbusdesk_support.memory_api.index_memory",
        fake_index_memory,
    )

def result_with(value: object, one: bool = False) -> MagicMock:
    result = MagicMock()
    if one:
        result.scalar_one.return_value = value
    else:
        result.scalar_one_or_none.return_value = value
    return result


def request_memory(
    method: str,
    key: str,
    session: AsyncMock,
    payload: dict[str, str] | None = None,
    user_id: str = "alice",
) -> Response:
    identity = Identity(
        user_id=user_id,
        tenant_id="aurora" if user_id == "alice" else "borealis",
        role="user",
    )

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            return client.request(
                method,
                f"/v1/memory/{key}",
                json=payload,
            )
    finally:
        app.dependency_overrides.clear()


def test_put_memory_returns_current_version() -> None:
    record = MemoryRecord(
        memory_id="M1",
        user_id="alice",
        memory_key="client_os",
        value="Linux",
        version=1,
        deleted_at=None,
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(record, one=True),
        MagicMock(),
    ]

    response = request_memory(
        "PUT",
        "client_os",
        session,
        {"value": "Linux"},
    )

    assert response.status_code == 200
    assert response.json()["version"] == 1
    session.commit.assert_awaited_once()


def test_read_active_memory() -> None:
    record = MemoryRecord(
        memory_id="M1",
        user_id="alice",
        memory_key="client_os",
        value="Linux",
        version=1,
        deleted_at=None,
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = result_with(record)

    response = request_memory("GET", "client_os", session)

    assert response.status_code == 200
    assert response.json()["value"] == "Linux"


def test_memory_is_not_returned() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = result_with(None)

    response = request_memory(
        "GET",
        "client_os",
        session,
        user_id="boris",
    )

    assert response.status_code == 404


def test_delete_memory_sets_tombstone() -> None:
    record = MemoryRecord(
        memory_id="M1",
        user_id="alice",
        memory_key="private_note",
        value="PRIVATE-TEST",
        version=1,
        deleted_at=None,
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        result_with(record),
        MagicMock(),
    ]

    response = request_memory("DELETE", "private_note", session)

    assert response.status_code == 204
    assert record.version == 2
    assert record.deleted_at is not None
    session.commit.assert_awaited_once()

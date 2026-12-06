from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support import memory_index
from nimbusdesk_support.models import MemoryRecord



@pytest.mark.asyncio
async def test_index_memory_uses_current_record_version(
    monkeypatch,
) -> None:
    vector = [1.0] + [0.0] * 383
    monkeypatch.setattr(
        memory_index,
        "embed_passage",
        lambda text: vector,
    )
    session = AsyncMock(spec=AsyncSession)
    record = MemoryRecord(
        memory_id="M1",
        user_id="alice",
        memory_key="client_os",
        value="Linux",
        version=2,
        deleted_at=None,
    )

    await memory_index.index_memory(session, record)

    session.execute.assert_awaited_once()
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_search_filters_deleted_and_stale_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector = [1.0] + [0.0] * 383
    monkeypatch.setattr(
        memory_index,
        "embed_query",
        lambda text: vector,
    )
    session = AsyncMock(spec=AsyncSession)
    result = MagicMock()
    result.all.return_value = []
    session.execute.return_value = result

    matches = await memory_index.search_memory_records(
        session,
        "alice",
        "operating system",
        3,
    )

    assert matches == []
    statement = session.execute.await_args.args[0]
    conditions = str(statement.whereclause)
    assert "memory_records.user_id" in conditions
    assert "memory_records.deleted_at IS NULL" in conditions
    assert (
        "memory_embeddings.version = memory_records.version"
        in conditions
    )

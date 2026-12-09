from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support import knowledge_search
from nimbusdesk_support.models import Identity


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["user", "operator"])
async def test_search_applies_current_and_access_filters(
    role: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        knowledge_search,
        "embed_query",
        lambda text: [1.0] + [0.0] * 383,
    )
    identity = Identity(
        user_id="alice" if role == "user" else "olga",
        tenant_id="aurora",
        role=role,
    )
    session = AsyncMock(spec=AsyncSession)
    result = MagicMock()
    result.all.return_value = []
    session.execute.return_value = result

    matches = await knowledge_search.search_knowledge(
        session,
        identity,
        "file limit",
        4,
    )

    assert matches == []
    statement = session.execute.await_args.args[0]
    conditions = str(
        statement.whereclause.compile(
            compile_kwargs={"literal_binds": True}
        )
    )
    assert "knowledge_documents.status" in conditions
    assert "knowledge_documents.scope" in conditions
    assert "knowledge_documents.tenant_id" in conditions
    if role == "operator":
        assert "'operator'" in conditions


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ranking", "expect_full_text"),
    [("vector", False), ("hybrid", True)],
)
async def test_ranking_mode_changes_ordering(
    ranking: str,
    expect_full_text: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        knowledge_search,
        "embed_query",
        lambda text: [1.0] + [0.0] * 383,
    )
    session = AsyncMock(spec=AsyncSession)
    result = MagicMock()
    result.all.return_value = []
    session.execute.return_value = result
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )

    await knowledge_search.search_knowledge(
        session,
        identity,
        "NOTE-731",
        4,
        ranking=ranking,
    )

    statement = session.execute.await_args.args[0]
    ordering = str(statement)
    assert ("ts_rank_cd" in ordering) is expect_full_text

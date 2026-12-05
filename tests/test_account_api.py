from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.domain_service import app
from nimbusdesk_support.models import Account, Identity


def test_account_requires_token() -> None:
    with TestClient(app) as client:
        response = client.get("/v1/account")

    assert response.status_code == 401


def test_account_uses_authenticated_tenant() -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = Account(
        tenant_id="aurora",
        name="Aurora",
        plan="Team",
        region="eu",
        storage_used_gib=120,
        storage_limit_gib=500,
    )

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get(
                "/v1/account",
                params={"tenant_id": "borealis"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["tenant_id"] == "aurora"
    assert response.json()["plan"] == "Team"
    session.get.assert_awaited_once_with(Account, "aurora")

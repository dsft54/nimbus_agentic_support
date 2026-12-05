from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, call

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.testclient import TestClient

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.domain_service import app
from nimbusdesk_support.models import Account, Identity, ServiceStatus


@pytest.mark.parametrize(
    ("user_id", "tenant_id", "plan", "region", "service_id", "status"),
    [
        ("alice", "aurora", "Team", "eu", "upload", "degraded"),
        ("boris", "borealis", "Business", "us", "auth", "outage"),
    ],
)
def test_service_status_uses_account_region(
    user_id: str,
    tenant_id: str,
    plan: str,
    region: str,
    service_id: str,
    status: str,
) -> None:
    identity = Identity(
        user_id=user_id,
        tenant_id=tenant_id,
        role="user",
    )
    account = Account(
        tenant_id=tenant_id,
        name=tenant_id.title(),
        plan=plan,
        region=region,
        storage_used_gib=1,
        storage_limit_gib=10,
    )
    expected_status = ServiceStatus(
        service_id=service_id,
        region=region,
        status=status,
        incident_id="INC-TEST",
        description="Test status",
    )
    session = AsyncMock(spec=AsyncSession)
    session.get.side_effect = [account, expected_status]

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get(
                f"/v1/services/{service_id}/status",
                params={"region": "eu" if region == "us" else "us"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["region"] == region
    assert response.json()["status"] == status
    assert session.get.await_args_list == [
        call(Account, tenant_id),
        call(ServiceStatus, (service_id, region)),
    ]


def test_unknown_service_returns_404() -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    account = Account(
        tenant_id="aurora",
        name="Aurora",
        plan="Team",
        region="eu",
        storage_used_gib=480,
        storage_limit_gib=500,
    )
    session = AsyncMock(spec=AsyncSession)
    session.get.side_effect = [account, None]

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get("/v1/services/unknown/status")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404


def test_invalid_service_id_is_rejected_before_database() -> None:
    identity = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    session = AsyncMock(spec=AsyncSession)

    async def fake_identity() -> Identity:
        return identity

    async def fake_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_current_identity] = fake_identity
    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get("/v1/services/INVALID/status")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    session.get.assert_not_called()

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.app import app
from nimbusdesk_support.database import get_session
from nimbusdesk_support.domain_service import app as domain_app


@pytest.mark.parametrize("application", [app, domain_app])
def test_dependencies_health(application: FastAPI) -> None:
    session = AsyncMock(spec=AsyncSession)

    async def fake_get_session() -> AsyncIterator[AsyncSession]:
        yield session

    application.dependency_overrides[get_session] = fake_get_session
    try:
        with TestClient(application) as client:
            response = client.get("/health/dependencies")
    finally:
        application.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    session.execute.assert_awaited_once()


@pytest.mark.parametrize("application", [app, domain_app])
def test_dependencies_health_database_unavailable(
    application: FastAPI,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = SQLAlchemyError("test failure")

    async def fake_get_session() -> AsyncIterator[AsyncSession]:
        yield session

    application.dependency_overrides[get_session] = fake_get_session
    try:
        with TestClient(application) as client:
           response = client.get("health/dependencies")
    finally:
        application.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "database": "unavailable",
    }

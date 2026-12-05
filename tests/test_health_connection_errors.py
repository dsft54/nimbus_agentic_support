from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession
from unittest.mock import AsyncMock

from nimbusdesk_support.app import app
from nimbusdesk_support.database import get_session
from nimbusdesk_support.domain_service import app as domain_app


@pytest.mark.parametrize("application", [app, domain_app])
@pytest.mark.parametrize("error", [OSError("DNS failure"), TimeoutError()])
def test_health_returns_503_on_connection_errors(
    application: FastAPI,
    error: Exception,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = error

    async def fake_get_session() -> AsyncIterator[AsyncSession]:
        yield session

    application.dependency_overrides[get_session] = fake_get_session
    try:
        with TestClient(application) as client:
            response = client.get("/health/dependencies")
    finally:
        application.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "database": "unavailable",
    }

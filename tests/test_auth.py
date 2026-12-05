from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.config import Settings
from nimbusdesk_support.models import Identity


@pytest.mark.asyncio
async def test_valid_token_loads_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(auth_tokens={"test-token": "alice"})
    monkeypatch.setattr(
        "nimbusdesk_support.auth.get_settings",
        lambda: settings,
    )
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = Identity(
        user_id="alice",
        tenant_id="aurora",
        role="user",
    )
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials="test-token",
    )

    identity = await get_current_identity(credentials, session)

    assert identity.tenant_id == "aurora"
    session.get.assert_awaited_once_with(Identity, "alice")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "credentials",
    [
        None,
        HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="unknown-token",
        ),
    ],
)
async def test_missing_or_unknown_token_is_rejected(
    credentials: HTTPAuthorizationCredentials | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(auth_tokens={"test-token": "alice"})
    monkeypatch.setattr(
        "nimbusdesk_support.auth.get_settings",
        lambda: settings,
    )
    session = AsyncMock(spec=AsyncSession)

    with pytest.raises(HTTPException) as error:
        await get_current_identity(credentials, session)

    assert error.value.status_code == 401
    session.get.assert_not_called()

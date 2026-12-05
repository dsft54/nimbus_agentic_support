from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import Identity

bearer_scheme = HTTPBearer(auto_error=False)


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_identity(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Identity:
    if credentials is None:
        raise unauthorized()

    user_id = get_settings().auth_tokens.get(credentials.credentials)
    if user_id is None:
        raise unauthorized()

    identity = await session.get(Identity, user_id)
    if identity is None:
        raise unauthorized()

    return identity

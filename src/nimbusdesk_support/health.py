import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.database import get_session

router = APIRouter()


@router.get("/health/dependencies")
async def dependencies_health(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JSONResponse:
    try:
        await asyncio.wait_for(
            session.execute(text("SELECT 1")),
            timeout=get_settings().database_health_timeout_seconds,
        )
    except (SQLAlchemyError, OSError, TimeoutError):
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "unavailable"},
        )

    return JSONResponse(content= {"status": "ok", "database": "ok"})

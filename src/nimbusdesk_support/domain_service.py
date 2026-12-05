from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.health import router as health_router
from nimbusdesk_support.models import Account, Identity, ServiceStatus
from nimbusdesk_support.schemas import (
    AccountResponse,
    ServiceStatusResponse,
)

app = FastAPI(title="NimbusDesk Domain Service", version="0.1.0")
app.include_router(health_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "domain"}


@app.get("/v1/account", response_model=AccountResponse)
async def read_account(
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Account:
    account = await session.get(Account, identity.tenant_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")

    return account


@app.get(
    "/v1/services/{service_id}/status",
    response_model=ServiceStatusResponse,
)
async def read_service_status(
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    service_id: Annotated[
        str,
        Path(pattern=r"^[a-z][a-z0-9_-]{0,63}$"),
    ],
) -> ServiceStatus:
    account = await session.get(Account, identity.tenant_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")

    service_status = await session.get(
        ServiceStatus,
        (service_id, account.region),
    )
    if service_status is None:
        raise HTTPException(
            status_code=404,
            detail="Service status not found",
        )

    return service_status

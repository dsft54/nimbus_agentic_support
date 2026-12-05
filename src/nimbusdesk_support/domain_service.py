from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.health import router as health_router
from nimbusdesk_support.models import Account, Identity
from nimbusdesk_support.schemas import AccountResponse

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

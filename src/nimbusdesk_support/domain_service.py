from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.telemetry import configure_telemetry
from nimbusdesk_support.faults import LostWriteResponseMiddleware
from nimbusdesk_support.health import router as health_router
from nimbusdesk_support.ticket_creation import router as ticket_creation_router
from nimbusdesk_support.models import (
    Account,
    Identity,
    ServiceStatus,
    Ticket,
)
from nimbusdesk_support.schemas import (
    AccountResponse,
    ServiceStatusResponse,
    TicketResponse,
)

app = FastAPI(title="NimbusDesk Domain Service", version="0.1.0")
app.include_router(health_router)
app.add_middleware(LostWriteResponseMiddleware)
app.include_router(ticket_creation_router)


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


@app.get("/v1/tickets/{ticket_id}", response_model=TicketResponse)
async def read_ticket(
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    ticket_id: Annotated[
        str,
        Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"),
    ],
) -> Ticket:
    if identity.role == "operator":
        access_rule = Ticket.tenant_id == identity.tenant_id
    else:
        access_rule = Ticket.user_id == identity.user_id

    statement = select(Ticket).where(
        Ticket.ticket_id == ticket_id,
        access_rule,
    )
    ticket = (
        await session.execute(statement)
    ).scalar_one_or_none()

    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    return ticket

configure_telemetry(app, "nimbusdesk-domain")

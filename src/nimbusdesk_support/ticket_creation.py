import hashlib
import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import (
    Account,
    Identity,
    ServiceStatus,
    Ticket,
    TicketCreationRequest,
)
from nimbusdesk_support.schemas import TicketResponse
from nimbusdesk_support.ticket_schemas import TicketCreateRequest

router = APIRouter()


def ticket_request_hash(
    identity: Identity,
    payload: TicketCreateRequest,
) -> str:
    content = {
        "user_id": identity.user_id,
        "tenant_id": identity.tenant_id,
        "ticket": payload.model_dump(mode="json"),
    }
    serialized = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@router.post(
    "/v1/tickets",
    response_model=TicketResponse,
    status_code=201,
)
async def create_ticket(
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: TicketCreateRequest,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._~-]+$",
        ),
    ],
) -> Ticket:
    request_hash = ticket_request_hash(identity, payload)

    await session.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtext(:lock_key))"
        ),
        {"lock_key": f"{identity.user_id}:{idempotency_key}"},
    )

    existing = (
        await session.execute(
            select(TicketCreationRequest).where(
                TicketCreationRequest.user_id == identity.user_id,
                TicketCreationRequest.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=409,
                detail="Idempotency key was used with different content",
            )

        ticket = await session.get(Ticket, existing.ticket_id)
        if ticket is None:
            raise HTTPException(
                status_code=500,
                detail="Stored ticket result is unavailable",
            )
        return ticket

    account = await session.get(Account, identity.tenant_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")

    service_status = await session.get(
        ServiceStatus,
        (payload.service_id, account.region),
    )
    if service_status is None:
        raise HTTPException(
            status_code=422,
            detail="Unknown service_id for the account region",
        )

    ticket = Ticket(
        ticket_id=f"T{uuid.uuid4().hex}",
        user_id=identity.user_id,
        tenant_id=identity.tenant_id,
        service_id=payload.service_id,
        subject=payload.subject,
        description=payload.description,
        priority=payload.priority,
        status="open",
    )
    creation_request = TicketCreationRequest(
        user_id=identity.user_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        ticket_id=ticket.ticket_id,
    )
    session.add_all([ticket, creation_request])
    await session.commit()

    return ticket

import uuid
from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import bearer_scheme, get_current_identity
from nimbusdesk_support.clients import get_domain_client
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import (
    Conversation,
    Identity,
    TicketProposal,
)
from nimbusdesk_support.schemas import TicketResponse
from nimbusdesk_support.support_schemas import (
    ConversationResponse,
    TicketConfirmationResponse,
    TicketProposalResponse,
)
from nimbusdesk_support.ticket_creation import ticket_request_hash
from nimbusdesk_support.ticket_schemas import TicketCreateRequest


router = APIRouter()


@router.post(
    "/v1/conversations",
    response_model=ConversationResponse,
    status_code=201,
)
async def create_conversation(
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Conversation:
    conversation = Conversation(
        conversation_id=f"C{uuid.uuid4().hex}",
        user_id=identity.user_id,
    )
    session.add(conversation)
    await session.commit()
    return conversation


@router.post(
    "/v1/conversations/{conversation_id}/ticket-proposals",
    response_model=TicketProposalResponse,
    status_code=201,
)
async def create_ticket_proposal(
    conversation_id: str,
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: TicketCreateRequest,
) -> TicketProposal:
    conversation = (
        await session.execute(
            select(Conversation)
            .where(
                Conversation.conversation_id == conversation_id,
                Conversation.user_id == identity.user_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    latest = (
        await session.execute(
            select(TicketProposal)
            .where(TicketProposal.conversation_id == conversation_id)
            .order_by(TicketProposal.revision.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if latest is not None and latest.status == "confirmed":
        raise HTTPException(
            status_code=409,
            detail="Confirmed proposal cannot be changed",
        )

    content_hash = ticket_request_hash(identity, payload)
    if (
        latest is not None
        and latest.status == "draft"
        and latest.content_hash == content_hash
    ):
        return latest

    revision = 1 if latest is None else latest.revision + 1
    if latest is not None:
        latest.status = "superseded"

    proposal = TicketProposal(
        proposal_id=f"P{uuid.uuid4().hex}",
        conversation_id=conversation_id,
        user_id=identity.user_id,
        revision=revision,
        service_id=payload.service_id,
        subject=payload.subject,
        description=payload.description,
        priority=payload.priority,
        content_hash=content_hash,
        status="draft",
        ticket_id=None,
        confirmed_at=None,
    )
    session.add(proposal)
    await session.commit()
    return proposal


@router.post(
    "/v1/proposals/{proposal_id}/confirm",
    response_model=TicketConfirmationResponse,
)
async def confirm_ticket_proposal(
    proposal_id: str,
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    client: Annotated[httpx.AsyncClient, Depends(get_domain_client)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._~-]+$",
        ),
    ],
    test_fault: Annotated[
        str | None,
        Header(alias="X-Test-Fault"),
    ] = None,
) -> TicketConfirmationResponse:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing bearer token")

    conversation_id = (
        await session.execute(
            select(TicketProposal.conversation_id).where(
                TicketProposal.proposal_id == proposal_id,
                TicketProposal.user_id == identity.user_id,
            )
        )
    ).scalar_one_or_none()

    if conversation_id is None:
        raise HTTPException(status_code=404, detail="Proposal not found")

    conversation = (
        await session.execute(
            select(Conversation)
            .where(
                Conversation.conversation_id == conversation_id,
                Conversation.user_id == identity.user_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    if conversation is None:
        raise HTTPException(status_code=404, detail="Proposal not found")

    proposal = await session.get(TicketProposal, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Proposal not found")

    latest = (
        await session.execute(
            select(TicketProposal)
            .where(TicketProposal.conversation_id == conversation_id)
            .order_by(TicketProposal.revision.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if latest is None or latest.proposal_id != proposal.proposal_id:
        raise HTTPException(
            status_code=409,
            detail="Only the latest proposal can be confirmed",
        )

    if proposal.status == "confirmed":
        if proposal.ticket_id is None:
            raise HTTPException(
                status_code=500,
                detail="Confirmed proposal has no ticket result",
            )
        return TicketConfirmationResponse(
            proposal_id=proposal.proposal_id,
            ticket_id=proposal.ticket_id,
            status="confirmed",
        )

    if proposal.status != "draft":
        raise HTTPException(
            status_code=409,
            detail="Proposal is not a draft",
        )

    payload = TicketCreateRequest(
        service_id=proposal.service_id,
        subject=proposal.subject,
        description=proposal.description,
        priority=proposal.priority,
    )
    if ticket_request_hash(identity, payload) != proposal.content_hash:
        raise HTTPException(
            status_code=409,
            detail="Proposal content hash does not match",
        )

    try:
        domain_headers = {
            "Authorization": f"Bearer {credentials.credentials}",
            "Idempotency-Key": idempotency_key,
        }
        if test_fault is not None:
            domain_headers["X-Test-Fault"] = test_fault

        response = await client.post(
            "/v1/tickets",
            json=payload.model_dump(mode="json"),
            headers=domain_headers,
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=503,
            detail="Domain service is unavailable; retry with the same key",
        ) from None

    if response.status_code != 201:
        if response.status_code in {400, 404, 409, 422}:
            raise HTTPException(
                status_code=response.status_code,
                detail="Domain service rejected the confirmation",
            )
        raise HTTPException(
            status_code=503,
            detail="Domain service failed; retry with the same key",
        )

    try:
        ticket = TicketResponse.model_validate(response.json())
    except (ValueError, ValidationError):
        raise HTTPException(
            status_code=502,
            detail="Domain service returned an invalid ticket response",
        ) from None

    proposal.status = "confirmed"
    proposal.ticket_id = ticket.ticket_id
    proposal.confirmed_at = datetime.now(UTC)
    await session.commit()

    return TicketConfirmationResponse(
        proposal_id=proposal.proposal_id,
        ticket_id=ticket.ticket_id,
        status="confirmed",
    )

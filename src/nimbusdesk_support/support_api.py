import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.models import (
    Conversation,
    Identity,
    TicketProposal,
)
from nimbusdesk_support.support_schemas import (
    ConversationResponse,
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

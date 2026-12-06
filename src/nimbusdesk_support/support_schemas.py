from pydantic import BaseModel, ConfigDict


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    conversation_id: str
    user_id: str


class TicketProposalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    proposal_id: str
    conversation_id: str
    revision: int
    service_id: str
    subject: str
    description: str
    priority: str
    content_hash: str
    status: str
    ticket_id: str | None


class TicketConfirmationResponse(BaseModel):
    proposal_id: str
    ticket_id: str
    status: str

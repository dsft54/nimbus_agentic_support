from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.knowledge_schemas import (
    KnowledgeSearchResponse,
)
from nimbusdesk_support.knowledge_search import search_knowledge
from nimbusdesk_support.models import Identity

router = APIRouter()


@router.get(
    "/v1/knowledge/search",
    response_model=list[KnowledgeSearchResponse],
)
async def search_knowledge_endpoint(
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    query: Annotated[str, Query(min_length=1, max_length=1000)],
    limit: Annotated[int, Query(ge=1, le=10)] = 4,
) -> list[KnowledgeSearchResponse]:
    matches = await search_knowledge(
        session,
        identity,
        query,
        limit,
    )
    return [
        KnowledgeSearchResponse(
            document_id=match.document.document_id,
            version=match.document.version,
            chunk_id=match.chunk.chunk_id,
            title=match.document.title,
            text=match.chunk.text,
            scope=match.document.scope,
            tenant_id=match.document.tenant_id,
            source_kind=match.document.source_kind,
            similarity=match.similarity,
        )
        for match in matches
    ]

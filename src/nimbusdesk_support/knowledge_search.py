import asyncio
from dataclasses import dataclass

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.embeddings import embed_query
from nimbusdesk_support.models import (
    Identity,
    KnowledgeChunk,
    KnowledgeDocument,
)


@dataclass(frozen=True)
class KnowledgeMatch:
    chunk: KnowledgeChunk
    document: KnowledgeDocument
    similarity: float


async def search_knowledge(
    session: AsyncSession,
    identity: Identity,
    query: str,
    limit: int,
) -> list[KnowledgeMatch]:
    vector = await asyncio.to_thread(embed_query, query)
    distance = KnowledgeChunk.embedding.cosine_distance(vector).label(
        "distance"
    )
    access_rule = or_(
        KnowledgeDocument.scope == "public",
        and_(
            KnowledgeDocument.scope == "tenant",
            KnowledgeDocument.tenant_id == identity.tenant_id,
        ),
        and_(
            identity.role == "operator",
            KnowledgeDocument.scope == "operator",
            KnowledgeDocument.tenant_id == identity.tenant_id,
        ),
    )
    statement = (
        select(KnowledgeChunk, KnowledgeDocument, distance)
        .join(
            KnowledgeDocument,
            and_(
                KnowledgeDocument.document_id
                == KnowledgeChunk.document_id,
                KnowledgeDocument.version == KnowledgeChunk.version,
            ),
        )
        .where(
            KnowledgeDocument.status == "current",
            access_rule,
        )
        .order_by(distance)
        .limit(limit)
    )
    rows = (await session.execute(statement)).all()

    return [
        KnowledgeMatch(
            chunk=chunk,
            document=document,
            similarity=max(
                -1.0,
                min(1.0, 1.0 - float(distance_value)),
            ),
        )
        for chunk, document, distance_value in rows
    ]

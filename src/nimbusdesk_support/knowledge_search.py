import asyncio
import json
from dataclasses import dataclass

from opentelemetry import trace
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal
from sqlalchemy import func

from nimbusdesk_support.embeddings import embed_query
from nimbusdesk_support.knowledge import KNOWLEDGE_INDEX_VERSION
from nimbusdesk_support.models import (
    Identity,
    KnowledgeChunk,
    KnowledgeDocument,
)

tracer = trace.get_tracer(__name__)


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
    ranking: Literal["vector", "hybrid"] = "vector",
) -> list[KnowledgeMatch]:
    with tracer.start_as_current_span("knowledge.search") as span:
        span.set_attributes(
            {
                "nimbusdesk.tenant_id": identity.tenant_id,
                "nimbusdesk.role": identity.role,
                "nimbusdesk.query": query,
                "nimbusdesk.search.limit": limit,
                "nimbusdesk.knowledge.ranking": ranking,
                "nimbusdesk.knowledge.index_version": (
                    KNOWLEDGE_INDEX_VERSION
                ),
                "nimbusdesk.knowledge.filters": json.dumps(
                    {
                        "status": "current",
                        "tenant_id": identity.tenant_id,
                        "role": identity.role,
                    },
                    sort_keys=True,
                ),
            }
        )

        vector = await asyncio.to_thread(embed_query, query)
        distance = KnowledgeChunk.embedding.cosine_distance(vector).label(
            "distance"
        )
        if ranking == "hybrid":
            text_query = func.websearch_to_tsquery("russian", query)
            lexical_rank = func.ts_rank_cd(
                func.to_tsvector(
                    "russian",
                    KnowledgeDocument.title + " " + KnowledgeChunk.text,
                ),
                text_query,
            )
            ordering = distance - 0.25 * lexical_rank
        else:
            ordering = distance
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
            .order_by(ordering)
            .limit(limit)
        )
        rows = (await session.execute(statement)).all()
        matches = [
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

        span.set_attribute(
            "nimbusdesk.knowledge.match_count",
            len(matches),
        )
        span.set_attribute(
            "nimbusdesk.knowledge.matches",
            json.dumps(
                [
                    {
                        "document_id": match.document.document_id,
                        "version": match.document.version,
                        "chunk_id": match.chunk.chunk_id,
                        "score": match.similarity,
                        "scope": match.document.scope,
                        "tenant_id": match.document.tenant_id,
                        "text": match.chunk.text,
                    }
                    for match in matches
                ],
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
        return matches

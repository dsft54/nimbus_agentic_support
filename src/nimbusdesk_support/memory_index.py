import asyncio
import json
from dataclasses import dataclass

from opentelemetry import trace
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.embeddings import embed_passage, embed_query
from nimbusdesk_support.models import MemoryEmbedding, MemoryRecord


tracer = trace.get_tracer(__name__)


async def index_memory(
    session: AsyncSession,
    record: MemoryRecord,
) -> None:
    vector = await asyncio.to_thread(
        embed_passage,
        f"{record.memory_key}\n{record.value}",
    )
    statement = (
        insert(MemoryEmbedding)
        .values(
            memory_id=record.memory_id,
            version=record.version,
            embedding=vector,
        )
        .on_conflict_do_update(
            constraint="memory_embeddings_pkey",
            set_={
                "version": record.version,
                "embedding": vector,
                "indexed_at": func.now(),
            },
        )
    )
    await session.execute(statement)


@dataclass(frozen=True)
class MemoryMatch:
    record: MemoryRecord
    similarity: float


async def search_memory_records(
    session: AsyncSession,
    user_id: str,
    query: str,
    limit: int,
) -> list[MemoryMatch]:
    with tracer.start_as_current_span("memory.search") as span:
        span.set_attributes(
            {
                "nimbusdesk.memory.query": query[:1000],
                "nimbusdesk.memory.limit": limit,
                "nimbusdesk.memory.filters": json.dumps(
                    {
                        "owner": "authenticated_user",
                        "deleted_at": None,
                        "embedding_version": "current_postgres_version",
                    },
                    sort_keys=True,
                ),
            }
        )
        vector = await asyncio.to_thread(embed_query, query)
        distance = MemoryEmbedding.embedding.cosine_distance(vector).label(
            "distance"
        )
        statement = (
            select(MemoryRecord, distance)
            .join(
                MemoryEmbedding,
                MemoryEmbedding.memory_id == MemoryRecord.memory_id,
            )
            .where(
                MemoryRecord.user_id == user_id,
                MemoryRecord.deleted_at.is_(None),
                MemoryEmbedding.version == MemoryRecord.version,
            )
            .order_by(distance)
            .limit(limit)
        )
        rows = (await session.execute(statement)).all()
        matches = [
            MemoryMatch(
                record=record,
                similarity=max(
                    -1.0,
                    min(1.0, 1.0 - float(distance_value)),
                ),
            )
            for record, distance_value in rows
        ]
        # Values are captured only for this synthetic educational dataset.
        # Disable value capture before using real personal data.
        span.set_attribute("nimbusdesk.memory.match_count", len(matches))
        span.set_attribute(
            "nimbusdesk.memory.matches",
            json.dumps(
                [
                    {
                        "memory_key": match.record.memory_key,
                        "value": match.record.value,
                        "version": match.record.version,
                        "score": match.similarity,
                    }
                    for match in matches
                ],
                ensure_ascii=False,
            )[:12_000],
        )
        return matches

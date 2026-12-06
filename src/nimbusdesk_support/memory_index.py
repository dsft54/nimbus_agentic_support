import asyncio
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.embeddings import embed_passage
from nimbusdesk_support.models import MemoryEmbedding, MemoryRecord
from nimbusdesk_support.embeddings import embed_passage, embed_query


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

    return [
        MemoryMatch(
            record=record,
            similarity=max(
                -1.0,
                min(1.0, 1.0 - float(distance_value)),
            ),
        )
        for record, distance_value in rows
    ]

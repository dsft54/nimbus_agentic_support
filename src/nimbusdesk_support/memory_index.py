import asyncio

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.embeddings import embed_passage
from nimbusdesk_support.models import MemoryEmbedding, MemoryRecord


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

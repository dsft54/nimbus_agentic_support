import asyncio

from sqlalchemy import delete, select

from nimbusdesk_support.database import session_factory
from nimbusdesk_support.memory_index import index_memory
from nimbusdesk_support.models import MemoryEmbedding, MemoryRecord


async def reindex_memory() -> None:
    async with session_factory() as session:
        records = (
            await session.execute(
                select(MemoryRecord).where(
                    MemoryRecord.deleted_at.is_(None)
                )
            )
        ).scalars().all()

        await session.execute(delete(MemoryEmbedding))
        for record in records:
            await index_memory(session, record)

        await session.commit()

    print(f"Reindexed {len(records)} active memory records")


if __name__ == "__main__":
    asyncio.run(reindex_memory())

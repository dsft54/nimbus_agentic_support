import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from nimbusdesk_support.auth import get_current_identity
from nimbusdesk_support.database import get_session
from nimbusdesk_support.memory_schemas import (
    MemoryResponse,
    MemoryValueRequest,
)
from nimbusdesk_support.models import (
    Identity,
    MemoryEmbedding,
    MemoryRecord,
)

router = APIRouter()
MemoryKey = Annotated[
    str,
    Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"),
]


@router.put("/v1/memory/{memory_key}", response_model=MemoryResponse)
async def put_memory(
    memory_key: MemoryKey,
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: MemoryValueRequest,
) -> MemoryRecord:
    statement = (
        insert(MemoryRecord)
        .values(
            memory_id=f"M{uuid.uuid4().hex}",
            user_id=identity.user_id,
            memory_key=memory_key,
            value=payload.value,
            version=1,
            deleted_at=None,
        )
        .on_conflict_do_update(
            constraint="uq_memory_records_user_key",
            set_={
                "value": payload.value,
                "version": MemoryRecord.version + 1,
                "deleted_at": None,
                "updated_at": func.now(),
            },
        )
        .returning(MemoryRecord)
    )
    record = (await session.execute(statement)).scalar_one()

    await session.execute(
        delete(MemoryEmbedding).where(
            MemoryEmbedding.memory_id == record.memory_id
        )
    )
    await session.commit()
    return record


@router.get("/v1/memory/{memory_key}", response_model=MemoryResponse)
async def read_memory(
    memory_key: MemoryKey,
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MemoryRecord:
    record = (
        await session.execute(
            select(MemoryRecord).where(
                MemoryRecord.user_id == identity.user_id,
                MemoryRecord.memory_key == memory_key,
                MemoryRecord.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()

    if record is None:
        raise HTTPException(status_code=404, detail="Memory not found")

    return record


@router.delete("/v1/memory/{memory_key}", status_code=204)
async def delete_memory(
    memory_key: MemoryKey,
    identity: Annotated[Identity, Depends(get_current_identity)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    record = (
        await session.execute(
            select(MemoryRecord)
            .where(
                MemoryRecord.user_id == identity.user_id,
                MemoryRecord.memory_key == memory_key,
                MemoryRecord.deleted_at.is_(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    if record is None:
        raise HTTPException(status_code=404, detail="Memory not found")

    record.version += 1
    record.deleted_at = datetime.now(UTC)
    await session.execute(
        delete(MemoryEmbedding).where(
            MemoryEmbedding.memory_id == record.memory_id
        )
    )
    await session.commit()

    return Response(status_code=204)

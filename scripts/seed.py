import asyncio
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from nimbusdesk_support.database import session_factory
from nimbusdesk_support.models import (
    Account,
    Identity,
    ServiceStatus,
    Ticket,
)

DATA_FILE = (
    Path(__file__).resolve().parents[1] / "data" / "service_state.json"
)
COLLECTIONS = (
    (Account, "accounts"),
    (Identity, "identities"),
    (ServiceStatus, "service_statuses"),
    (Ticket, "tickets"),
)


async def seed() -> None:
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported service_state schema_version")

    async with session_factory() as session:
        async with session.begin():
            for model, collection_name in COLLECTIONS:
                rows = payload.get(collection_name)
                if not isinstance(rows, list):
                    raise ValueError(f"Missing collection: {collection_name}")
                if not rows:
                    continue

                statement = (
                    insert(model)
                    .values(rows)
                    .on_conflict_do_nothing()
                )
                await session.execute(statement)

        counts = {}
        for model, collection_name in COLLECTIONS:
            statement = select(func.count()).select_from(model)
            counts[collection_name] = (
                await session.execute(statement)
            ).scalar_one()

    print(json.dumps(counts, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(seed())

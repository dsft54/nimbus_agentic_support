import asyncio
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, func, select

from nimbusdesk_support.database import session_factory
from nimbusdesk_support.knowledge_search import search_knowledge
from nimbusdesk_support.models import (
    Identity,
    KnowledgeChunk,
    KnowledgeDocument,
)
from scripts.index_knowledge import index_knowledge


DOCUMENT_ID = "demo_document_update"
DATA_FILE = Path("data/knowledge.jsonl")
OUTPUT_FILE = Path("artifacts/document-update-check.json")


def document(version: int, status: str, retention: int) -> str:
    return json.dumps(
        {
            "document_id": DOCUMENT_ID,
            "version": version,
            "title": "ZZUPDATE проверка обновления документа",
            "text": (
                "ZZUPDATE уникальная проверка индекса. "
                f"Демонстрационный срок хранения: {retention} минут."
            ),
            "scope": "public",
            "tenant_id": None,
            "status": status,
            "source_kind": "manual",
        },
        ensure_ascii=False,
    )


async def cleanup() -> None:
    async with session_factory() as session:
        await session.execute(
            delete(KnowledgeDocument).where(
                KnowledgeDocument.document_id == DOCUMENT_ID
            )
        )
        await session.commit()


async def search_versions() -> list[int]:
    async with session_factory() as session:
        matches = await search_knowledge(
            session,
            Identity(
                user_id="document-update-check",
                tenant_id="aurora",
                role="user",
            ),
            "ZZUPDATE уникальная проверка индекса срок хранения",
            limit=10,
        )
        return [
            match.document.version
            for match in matches
            if match.document.document_id == DOCUMENT_ID
        ]


async def chunk_count() -> int:
    async with session_factory() as session:
        return (
            await session.execute(
                select(func.count())
                .select_from(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == DOCUMENT_ID)
            )
        ).scalar_one()


async def main() -> None:
    original = DATA_FILE.read_text(encoding="utf-8").rstrip()
    await cleanup()
    try:
        with tempfile.TemporaryDirectory(prefix="nimbusdesk-update-") as directory:
            corpus = Path(directory) / "knowledge.jsonl"

            corpus.write_text(
                original + "\n" + document(1, "current", 10) + "\n",
                encoding="utf-8",
            )
            await index_knowledge(corpus)
            before = await search_versions()
            assert before == [1], f"Version 1 was not retrieved: {before}"

            corpus.write_text(
                original
                + "\n"
                + document(1, "obsolete", 10)
                + "\n"
                + document(2, "current", 20)
                + "\n",
                encoding="utf-8",
            )
            await index_knowledge(corpus)
            after = await search_versions()
            assert after == [2], f"Only version 2 must be retrieved: {after}"
            chunks_after_update = await chunk_count()

            await index_knowledge(corpus)
            chunks_after_reindex = await chunk_count()
            assert chunks_after_reindex == chunks_after_update, (
                "Repeated indexing created duplicate chunks"
            )

        result = {
            "status": "passed",
            "measured_at": datetime.now(UTC).isoformat(),
            "document_id": DOCUMENT_ID,
            "versions_before": before,
            "versions_after": after,
            "chunks_after_update": chunks_after_update,
            "chunks_after_reindex": chunks_after_reindex,
            "source_corpus_modified": False,
        }
        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_FILE.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        await cleanup()


if __name__ == "__main__":
    asyncio.run(main())

import asyncio
import argparse
import json
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from nimbusdesk_support.database import session_factory
from nimbusdesk_support.embeddings import embed_passage
from nimbusdesk_support.knowledge import (
    chunk_knowledge_document,
    knowledge_content_hash,
    read_knowledge_jsonl,
)
from nimbusdesk_support.models import (
    KnowledgeChunk,
    KnowledgeDocument,
)

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "knowledge.jsonl"


async def index_knowledge(path: Path = DATA_FILE) -> None:
    documents = read_knowledge_jsonl(path)
    indexed_versions = 0
    indexed_chunks = 0

    async with session_factory() as session:
        async with session.begin():
            for document in documents:
                key = (document.document_id, document.version)
                content_hash = knowledge_content_hash(document)
                existing = await session.get(KnowledgeDocument, key)

                if (
                    existing is not None
                    and existing.content_hash != content_hash
                ):
                    raise ValueError(
                        "Content changed without a version increment: "
                        f"{document.document_id}/{document.version}"
                    )

                if document.status == "current":
                    await session.execute(
                        update(KnowledgeDocument)
                        .where(
                            KnowledgeDocument.document_id
                            == document.document_id,
                            KnowledgeDocument.version
                            != document.version,
                            KnowledgeDocument.status == "current",
                        )
                        .values(status="obsolete")
                    )

                document_values = document.model_dump(mode="python")
                statement = (
                    insert(KnowledgeDocument)
                    .values(
                        **document_values,
                        content_hash=content_hash,
                    )
                    .on_conflict_do_update(
                        constraint="knowledge_documents_pkey",
                        set_={
                            "title": document.title,
                            "text": document.text,
                            "scope": document.scope,
                            "tenant_id": document.tenant_id,
                            "status": document.status,
                            "source_kind": document.source_kind,
                            "content_hash": content_hash,
                        },
                    )
                )
                await session.execute(statement)

                if existing is not None:
                    continue

                chunks = chunk_knowledge_document(document)
                for chunk in chunks:
                    vector = await asyncio.to_thread(
                        embed_passage,
                        chunk.text,
                    )
                    session.add(
                        KnowledgeChunk(
                            document_id=document.document_id,
                            version=document.version,
                            chunk_id=chunk.chunk_id,
                            ordinal=chunk.ordinal,
                            text=chunk.text,
                            content_hash=chunk.content_hash,
                            embedding=vector,
                        )
                    )
                    indexed_chunks += 1

                indexed_versions += 1

        document_count = (
            await session.execute(
                select(func.count()).select_from(KnowledgeDocument)
            )
        ).scalar_one()
        chunk_count = (
            await session.execute(
                select(func.count()).select_from(KnowledgeChunk)
            )
        ).scalar_one()

    print(
        json.dumps(
            {
                "documents": document_count,
                "chunks": chunk_count,
                "new_versions": indexed_versions,
                "new_chunks": indexed_chunks,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "path",
        type=Path,
        nargs="?",
        default=DATA_FILE,
    )
    arguments = parser.parse_args()
    asyncio.run(index_knowledge(arguments.path))
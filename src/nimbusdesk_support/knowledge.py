import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


KNOWLEDGE_INDEX_VERSION = (
    "multilingual-e5-small-384/chunk-1200-overlap-150/v1"
)


class KnowledgeDocumentInput(BaseModel):
    document_id: str = Field(min_length=1, max_length=128)
    version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1)
    scope: Literal["public", "tenant", "operator"]
    tenant_id: str | None
    status: Literal["current", "obsolete"]
    source_kind: Literal["manual", "imported_note"]


@dataclass(frozen=True)
class KnowledgeChunkData:
    chunk_id: str
    ordinal: int
    text: str
    content_hash: str


def read_knowledge_jsonl(
    path: Path,
) -> list[KnowledgeDocumentInput]:
    documents = []
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                document = KnowledgeDocumentInput.model_validate(payload)
            except (ValueError, TypeError) as error:
                raise ValueError(
                    f"Invalid knowledge document at line {line_number}"
                ) from error
            documents.append(document)
    return documents


def knowledge_content_hash(
    document: KnowledgeDocumentInput,
) -> str:
    content = f"{document.title.strip()}\n{document.text.strip()}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def chunk_knowledge_document(
    document: KnowledgeDocumentInput,
    max_chars: int = 1200,
    overlap: int = 150,
) -> list[KnowledgeChunkData]:
    if max_chars < 20:
        raise ValueError("max_chars must be at least 20")
    if overlap < 0 or overlap >= max_chars // 2:
        raise ValueError("overlap must be less than half of max_chars")

    text = " ".join(document.text.split())
    if not text:
        raise ValueError("Cannot chunk an empty document")

    fragments = []
    start = 0
    ordinal = 0

    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            breakpoint = text.rfind(
                " ",
                start + max_chars // 2,
                end,
            )
            if breakpoint != -1:
                end = breakpoint

        fragment = text[start:end].strip()
        if fragment:
            fragment_hash = hashlib.sha256(
                fragment.encode("utf-8")
            ).hexdigest()
            stable_id = (
                f"{document.document_id}:{document.version}:"
                f"{ordinal}:{fragment}"
            )
            chunk_id = hashlib.sha256(
                stable_id.encode("utf-8")
            ).hexdigest()
            fragments.append(
                KnowledgeChunkData(
                    chunk_id=chunk_id,
                    ordinal=ordinal,
                    text=fragment,
                    content_hash=fragment_hash,
                )
            )
            ordinal += 1

        if end >= len(text):
            break

        next_start = max(0, end - overlap)
        if next_start <= start:
            next_start = start + max_chars - overlap
        start = next_start

    return fragments

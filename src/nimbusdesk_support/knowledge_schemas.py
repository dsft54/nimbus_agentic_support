from pydantic import BaseModel


class KnowledgeSearchResponse(BaseModel):
    document_id: str
    version: int
    chunk_id: str
    title: str
    text: str
    scope: str
    tenant_id: str | None
    source_kind: str
    similarity: float

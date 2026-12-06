from pydantic import BaseModel, ConfigDict, Field


class MemoryValueRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    value: str = Field(min_length=1, max_length=10_000)


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    memory_id: str
    memory_key: str
    value: str
    version: int


class MemorySearchResponse(BaseModel):
    memory_id: str
    memory_key: str
    value: str
    version: int
    similarity: float

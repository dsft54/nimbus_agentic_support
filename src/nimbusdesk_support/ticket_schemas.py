from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TicketCreateRequest(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    service_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z][a-z0-9_-]{0,63}$",
    )
    subject: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=10_000)
    priority: Literal["P1", "P2", "P3"]

from typing import Literal

from openai.types.chat import ChatCompletionToolParam
from pydantic import BaseModel, ConfigDict, Field


class EmptyToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServiceStatusArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: Literal["upload", "auth", "search"]


class TicketArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str = Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
    )


TOOL_SCHEMAS: list[ChatCompletionToolParam] = [
    {
        "type": "function",
        "function": {
            "name": "get_account",
            "description": (
                "Получить фактический тариф, регион и квоту "
                "текущей организации пользователя"
            ),
            "parameters": EmptyToolArguments.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_service_status",
            "description": (
                "Проверить актуальное состояние upload, auth или search "
                "в регионе текущей организации"
            ),
            "parameters": ServiceStatusArguments.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ticket",
            "description": (
                "Получить обращение, если оно принадлежит пользователю "
                "или доступно оператору его организации"
            ),
            "parameters": TicketArguments.model_json_schema(),
        },
    },
]

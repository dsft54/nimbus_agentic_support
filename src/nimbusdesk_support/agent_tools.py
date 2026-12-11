from typing import Literal

from openai.types.chat import ChatCompletionToolParam
from pydantic import BaseModel, ConfigDict, Field


from nimbusdesk_support.ticket_schemas import TicketCreateRequest


class EmptyToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServiceStatusArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: Literal["upload", "auth", "search"]


class KnowledgeSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=500)


class TicketArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str = Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
    )


TOOL_SCHEMAS: list[ChatCompletionToolParam] = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": (
                "Найти актуальные доступные фрагменты документации, если "
                "начального контекста недостаточно. tenant и права доступа "
                "применяются доверенным кодом, а не аргументами модели."
            ),
            "parameters": KnowledgeSearchArguments.model_json_schema(),
        },
    },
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
    {
        "type": "function",
        "function": {
            "name": "prepare_ticket",
            "description": (
                "Немедленно подготовить проект обращения, если пользователь "
                "просит подготовить или создать обращение. Не запрашивать "
                "дополнительные сведения, если проблема описана. Для проблем "
                "с загрузкой использовать service_id=upload. Сохраняет только "
                "черновик и возвращает proposal_id; не создаёт обращение."
            ),
            "parameters": TicketCreateRequest.model_json_schema(),
        },
    },
]

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from openai import AsyncOpenAI, OpenAIError

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.llm_client import get_llm_client

router = APIRouter()


@router.get("/health/llm")
async def llm_health(
    client: Annotated[AsyncOpenAI, Depends(get_llm_client)],
) -> JSONResponse:
    expected_model = get_settings().llm_model
    try:
        models = await client.models.list()
    except OpenAIError:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "llm": "unavailable"},
        )

    available = any(
        model.id == expected_model
        for model in models.data
    )
    if not available:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "llm": "model_unavailable",
                "model": expected_model,
            },
        )

    return JSONResponse(
        content={"status": "ok", "llm": "available", "model": expected_model}
    )

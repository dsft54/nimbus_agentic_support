from collections.abc import AsyncIterator

import httpx

from nimbusdesk_support.config import get_settings


async def get_domain_client() -> AsyncIterator[httpx.AsyncClient]:
    settings = get_settings()
    async with httpx.AsyncClient(
        base_url=settings.domain_service_url,
        timeout=settings.domain_request_timeout_seconds,
    ) as client:
        yield client

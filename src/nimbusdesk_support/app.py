from fastapi import FastAPI

from nimbusdesk_support.chat_api import router as chat_router
from nimbusdesk_support.health import router as health_router
from nimbusdesk_support.knowledge_api import router as knowledge_router
from nimbusdesk_support.llm_api import router as llm_router
from nimbusdesk_support.memory_api import router as memory_router
from nimbusdesk_support.support_api import router as support_router
from nimbusdesk_support.telemetry import configure_telemetry

app = FastAPI(title="NimbusDesk Support", version="0.1.0")
app.include_router(health_router)
app.include_router(chat_router)
app.include_router(llm_router)
app.include_router(knowledge_router)
app.include_router(memory_router)
app.include_router(support_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "support"}


configure_telemetry(app, "nimbusdesk-support")

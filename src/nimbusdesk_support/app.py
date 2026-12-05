from fastapi import FastAPI

from nimbusdesk_support.health import router as health_router

app = FastAPI(title="NimbusDesk Support", version="0.1.0")
app.include_router(health_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "support"}

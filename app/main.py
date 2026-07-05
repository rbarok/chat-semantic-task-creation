"""FastAPI application entrypoint."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.eval_health import router as eval_health_router
from api.review_turns import router as review_turns_router
from api.chat import router as chat_router
from api.conversation_analysis import router as conversation_analysis_router
from api.eval_workers import router as eval_workers_router
from api.session import router as session_router
from api.lakebase_browser import router as lakebase_browser_router
from api.mlflow_experiment import router as mlflow_experiment_router
from api.task_proposals import router as task_proposals_router
from api.tasks import router as tasks_router
from api.temperature import router as temperature_router

_DEPLOYED = bool(os.environ.get("DATABRICKS_APP_NAME"))
_DIST = Path(__file__).resolve().parent.parent / "dist"

app = FastAPI(
    title="llm-task-chat-app",
    version="0.1.0",
    description="Governed chat API — LLM assist with confirmed Lakebase task writes",
    docs_url=None if _DEPLOYED else "/docs",
    redoc_url=None if _DEPLOYED else "/redoc",
    openapi_url=None if _DEPLOYED else "/openapi.json",
)

app.include_router(chat_router)
app.include_router(eval_health_router)
app.include_router(review_turns_router)
app.include_router(conversation_analysis_router)
app.include_router(eval_workers_router)
app.include_router(session_router)
app.include_router(lakebase_browser_router)
app.include_router(mlflow_experiment_router)
app.include_router(task_proposals_router)
app.include_router(tasks_router)
app.include_router(temperature_router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def index():
    index_file = _DIST / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {"status": "ok", "message": "API ready — UI not bundled"}


if (_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.composer import local_demo
from app.database import get_session, init_db
from app.request_logging import RequestLoggingMiddleware
from app.routers import capabilities, composer, coordination, dashboard, documents, users


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    local_demo.seed_demo_snapshot()
    yield


app = FastAPI(
    title="Composition Workspace & Coordination Console",
    description=(
        "A writing/document editor with version history and comments, "
        "paired with a coordination console for task assignment and "
        "project-wide status tracking."
    ),
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(RequestLoggingMiddleware)

app.include_router(users.router)
app.include_router(documents.router)
app.include_router(coordination.router)
app.include_router(dashboard.router)
app.include_router(capabilities.router)
app.include_router(composer.router)
app.include_router(local_demo.router)


@app.get("/healthz", tags=["Operations"])
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz", tags=["Operations"])
def readiness(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable", "message": "Workspace database is unavailable."},
        ) from exc
    return {"status": "ready"}


app.mount("/", StaticFiles(directory="static", html=True), name="static")

import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from app.composer.contracts import CompositionConfig, ObjectiveSpec, PolicyContext, RegistrySnapshot
from app.composer.selector import compose_system
from app.composer.store import get_snapshot_or_404, save_snapshot
from app.database import engine, get_session


router = APIRouter(prefix="/composer/local-demo", include_in_schema=False)
SNAPSHOT_ID = "snap-demo-2026-01"
LOOPBACK_HOSTS = {"127.0.0.1", "::1"}


def demo_enabled() -> bool:
    return os.getenv("COMPOSER_LOCAL_DEMO") == "1"


def approved_snapshot() -> RegistrySnapshot:
    return RegistrySnapshot.model_validate_json(
        Path(__file__).with_name("demo_snapshot.json").read_text(encoding="utf-8")
    )


def seed_demo_snapshot() -> None:
    if demo_enabled():
        with Session(engine) as session:
            save_snapshot(session, approved_snapshot())


def require_local_demo(request: Request) -> None:
    if (
        not demo_enabled()
        or request.client is None
        or request.client.host not in LOOPBACK_HOSTS
        or request.url.hostname not in {"127.0.0.1", "::1", "localhost"}
    ):
        raise HTTPException(404, "Local demo is unavailable.")


class DemoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=4000)
    required_capabilities: list[str] = Field(min_length=1, max_length=3)
    deny_permissions: bool = False


@router.get("", dependencies=[Depends(require_local_demo)])
def demo_status() -> dict[str, str]:
    return {"snapshot_id": SNAPSHOT_ID}


@router.post("/validate", response_model=CompositionConfig, dependencies=[Depends(require_local_demo)])
def validate_demo(
    draft: DemoDraft,
    session: Annotated[Session, Depends(get_session)],
) -> CompositionConfig:
    snapshot = get_snapshot_or_404(session, SNAPSHOT_ID)
    if snapshot.compute_hash() != approved_snapshot().compute_hash():
        raise HTTPException(409, "The installed demo snapshot differs from the approved snapshot.")

    policy = PolicyContext(
        tenant_id="tenant-a",
        jurisdiction="in",
        granted_permissions=[] if draft.deny_permissions else ["compose:read", "doc:write"],
    )
    objective = ObjectiveSpec(
        title=draft.title,
        description=draft.title,
        required_capabilities=draft.required_capabilities,
    )
    return compose_system(objective, snapshot, policy, actor="aryan")

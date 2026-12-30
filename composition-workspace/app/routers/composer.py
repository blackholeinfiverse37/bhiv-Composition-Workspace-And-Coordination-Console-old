"""FastAPI router for BHIV Sovereign Agent Composer (Rhugved's core scope)."""

from __future__ import annotations

import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.composer.adapters import (
    HttpCapabilityRegistryAdapter,
    RegistryUnavailableError,
)
from app.composer.contracts import (
    CapabilityManifest,
    CapabilityStatus,
    CompositionConfig,
    IntegrationResult,
    ObjectiveSpec,
    PolicyContext,
    RegistrySnapshot,
    RuntimeIdentityCard,
    UnconfiguredTantraHandoffAdapter,
)
from app.composer.discovery import discover_capabilities, get_capability_detail
from app.composer.selector import compose_system
from app.composer.store import (
    compare_revisions,
    get_composition_or_404,
    get_revision_or_404,
    get_snapshot_or_404,
    render_readable_summary,
    reproduce_revision,
    save_composition_revision,
    save_snapshot,
)
from app.database import get_session
from app.models import (
    CompositionRecord,
    CompositionRevision,
    RegistrySnapshotRecord,
)

router = APIRouter(prefix="/composer", tags=["sovereign-agent-composer"])


class ComposeRequest(BaseModel):
    snapshot_id: str
    objective: ObjectiveSpec
    policy_context: PolicyContext = Field(default_factory=PolicyContext)
    composition_id: Optional[str] = None
    save: bool = False
    actor: str = "system"


class RevisionRequest(BaseModel):
    snapshot_id: str
    objective: Optional[ObjectiveSpec] = None
    policy_context: Optional[PolicyContext] = None
    actor: str = "system"


@router.get("/identity", response_model=RuntimeIdentityCard)
def get_runtime_identity():
    """Return the Runtime Identity Card and explicit authority boundaries."""
    return RuntimeIdentityCard()


@router.get("/health")
def composer_health():
    """Operational health & honest ecosystem integration status."""
    registry_status = (
        "live_configured"
        if HttpCapabilityRegistryAdapter.from_env().is_configured()
        else "snapshot_ingestion_only_live_endpoint_unconfigured"
    )
    return {
        "status": "healthy",
        "service": "bhiv-sovereign-agent-composer",
        "version": "1.0.0",
        "correlation_id": f"health-{uuid.uuid4().hex[:12]}",
        "core_engine": "operational",
        "ecosystem_integrations": {
            "BIQOS / CXO Suite": "blocked_external_owner",
            "Capability Registry": registry_status,
            "Runtime Registry / Agent Fabric": "blocked_external_owner",
            "TANTRA / Workflow Executor": "blocked_live_endpoint_unconfigured",
            "TMS / GC / MDU": "blocked_external_owner",
            "Bucket + Replay": "blocked_external_owner",
            "InsightFlow": "blocked_external_owner",
            "Niyantran Kendra (Raj)": "blocked_external_owner",
            "Pravah (Rayyan / Alay)": "blocked_external_owner",
        },
    }


@router.get("/ready")
def composer_readiness(session: Session = Depends(get_session)):
    """Readiness probe verifying SQLite database connectivity."""
    session.exec(select(RegistrySnapshotRecord).limit(1)).all()
    return {"ready": True, "database": "connected"}


# ---------- Registry Snapshots & Discovery ----------
@router.post("/snapshots/sync", status_code=201)
def sync_live_snapshot(
    tenant_id: Optional[str] = Query(default=None),
    jurisdiction: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Fetch and persist the latest RegistrySnapshot from the live Capability Registry."""
    adapter = HttpCapabilityRegistryAdapter.from_env()
    try:
        snapshot = adapter.fetch_snapshot(
            tenant_id=tenant_id,
            jurisdiction=jurisdiction,
            correlation_id=f"sync-{uuid.uuid4().hex[:12]}",
        )
    except RegistryUnavailableError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        )
    rec = save_snapshot(session, snapshot)
    return {
        "snapshot_id": rec.snapshot_id,
        "source": rec.source,
        "snapshot_hash": rec.snapshot_hash,
        "manifest_count": rec.manifest_count,
        "created_at": rec.created_at,
    }


@router.post("/snapshots", status_code=201)
def ingest_snapshot(
    snapshot: RegistrySnapshot, session: Session = Depends(get_session)
):
    """Persist an authoritative RegistrySnapshot for deterministic composition."""
    rec = save_snapshot(session, snapshot)
    return {
        "snapshot_id": rec.snapshot_id,
        "source": rec.source,
        "snapshot_hash": rec.snapshot_hash,
        "manifest_count": rec.manifest_count,
        "created_at": rec.created_at,
    }


@router.get("/snapshots")
def list_snapshots(session: Session = Depends(get_session)):
    records = session.exec(
        select(RegistrySnapshotRecord).order_by(RegistrySnapshotRecord.created_at.desc())
    ).all()
    return [
        {
            "snapshot_id": r.snapshot_id,
            "source": r.source,
            "snapshot_hash": r.snapshot_hash,
            "manifest_count": r.manifest_count,
            "created_at": r.created_at,
        }
        for r in records
    ]


@router.get("/snapshots/{snapshot_id}", response_model=RegistrySnapshot)
def get_snapshot(snapshot_id: str, session: Session = Depends(get_session)):
    return get_snapshot_or_404(session, snapshot_id)


@router.get("/capabilities", response_model=list[CapabilityManifest])
def search_capabilities(
    snapshot_id: str = Query(..., description="Authoritative snapshot ID"),
    query: Optional[str] = Query(default=None),
    layer: Optional[str] = Query(default=None),
    owner: Optional[str] = Query(default=None),
    status: Optional[CapabilityStatus] = Query(default=None),
    tag: Optional[str] = Query(default=None),
    tenant_id: Optional[str] = Query(default=None),
    jurisdiction: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    snapshot = get_snapshot_or_404(session, snapshot_id)
    return discover_capabilities(
        snapshot,
        query=query,
        layer=layer,
        owner=owner,
        status=status,
        tag=tag,
        tenant_id=tenant_id,
        jurisdiction=jurisdiction,
    )


@router.get("/capabilities/{capability_id}", response_model=CapabilityManifest)
def capability_detail(
    capability_id: str,
    snapshot_id: str = Query(...),
    version: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    snapshot = get_snapshot_or_404(session, snapshot_id)
    cap = get_capability_detail(snapshot, capability_id, version=version)
    if cap is None:
        raise HTTPException(
            status_code=404,
            detail=f"Capability '{capability_id}' not found in snapshot '{snapshot_id}'",
        )
    return cap


# ---------- Deterministic Composition, Persistence, Compare, Export ----------
@router.post("/compose", response_model=CompositionConfig)
def compose(payload: ComposeRequest, session: Session = Depends(get_session)):
    """Run deterministic selection, dependency resolution, compatibility check, and graph/config generation."""
    snapshot = get_snapshot_or_404(session, payload.snapshot_id)
    target_version = 1
    if payload.save and payload.composition_id:
        existing = session.exec(
            select(CompositionRecord).where(
                CompositionRecord.composition_uid == payload.composition_id
            )
        ).first()
        if existing:
            target_version = existing.current_version + 1

    config = compose_system(
        objective=payload.objective,
        snapshot=snapshot,
        policy=payload.policy_context,
        composition_id=payload.composition_id,
        version=target_version,
        actor=payload.actor,
    )
    if payload.save:
        save_composition_revision(session, config, actor=payload.actor)
    return config


@router.get("/compositions")
def list_compositions(
    tenant_id: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    query = select(CompositionRecord)
    if tenant_id:
        query = query.where(CompositionRecord.tenant_id == tenant_id)
    rows = session.exec(query.order_by(CompositionRecord.updated_at.desc())).all()
    return [
        {
            "composition_id": r.composition_uid,
            "title": r.title,
            "current_version": r.current_version,
            "latest_valid": r.latest_valid,
            "tenant_id": r.tenant_id,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]


@router.get("/compositions/{composition_uid}", response_model=CompositionConfig)
def get_composition(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    record = get_composition_or_404(session, composition_uid)
    ver = version or record.current_version
    rev = get_revision_or_404(session, record.id, ver)  # type: ignore[arg-type]
    return CompositionConfig.model_validate_json(rev.config_json)


@router.post("/compositions/{composition_uid}/revisions", response_model=CompositionConfig)
def create_revision(
    composition_uid: str,
    payload: RevisionRequest,
    session: Session = Depends(get_session),
):
    record = get_composition_or_404(session, composition_uid)
    snapshot = get_snapshot_or_404(session, payload.snapshot_id)
    objective = payload.objective or ObjectiveSpec.model_validate_json(
        record.objective_json
    )
    policy = payload.policy_context or PolicyContext.model_validate_json(
        record.policy_json
    )
    next_version = record.current_version + 1
    config = compose_system(
        objective=objective,
        snapshot=snapshot,
        policy=policy,
        composition_id=composition_uid,
        version=next_version,
        actor=payload.actor,
    )
    save_composition_revision(session, config, actor=payload.actor)
    return config


@router.post("/compositions/{composition_uid}/reproduce")
def reproduce(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Re-run composition from stored inputs + snapshot and verify hash equality."""
    return reproduce_revision(session, composition_uid, version_number=version)


@router.get("/compositions/{composition_uid}/compare")
def compare(
    composition_uid: str,
    v1: int = Query(...),
    v2: int = Query(...),
    session: Session = Depends(get_session),
):
    return compare_revisions(session, composition_uid, v1, v2)


@router.get("/compositions/{composition_uid}/export")
def export_composition(
    composition_uid: str,
    format: Literal["json", "summary"] = Query(default="json"),
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    record = get_composition_or_404(session, composition_uid)
    ver = version or record.current_version
    rev = get_revision_or_404(session, record.id, ver)  # type: ignore[arg-type]
    config = CompositionConfig.model_validate_json(rev.config_json)
    if format == "summary":
        return PlainTextResponse(content=render_readable_summary(config))
    return config


@router.post("/compositions/{composition_uid}/handoff", response_model=IntegrationResult)
def handoff_to_tantra(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Validate hand-off boundary to TANTRA. Rejects invalid compositions and reports live blocker."""
    record = get_composition_or_404(session, composition_uid)
    ver = version or record.current_version
    rev = get_revision_or_404(session, record.id, ver)  # type: ignore[arg-type]
    config = CompositionConfig.model_validate_json(rev.config_json)

    if not config.is_valid or not config.handoff_boundary.ready_for_handoff:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "HANDOFF_BLOCKED",
                "message": "Invalid composition cannot be handed off to TANTRA.",
                "diagnostics": [d.model_dump(mode="json") for d in config.diagnostics],
            },
        )

    adapter = UnconfiguredTantraHandoffAdapter()
    correlation_id = config.provenance.get("correlation_id", f"handoff-{uuid.uuid4().hex[:8]}")
    return adapter.submit_config(config, correlation_id=correlation_id)

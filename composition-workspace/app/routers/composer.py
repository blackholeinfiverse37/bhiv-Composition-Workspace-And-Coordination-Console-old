"""FastAPI router for BHIV Sovereign Agent Composer (Rhugved's core scope)."""

from __future__ import annotations

import uuid
from time import perf_counter
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.composer.adapters import (
    HttpBucketEvidenceAdapter,
    HttpCapabilityRegistryAdapter,
    HttpMduAdapter,
    HttpTantraHandoffAdapter,
    RegistryUnavailableError,
    build_ecosystem_matrix,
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
)
from app.composer.discovery import discover_capabilities, get_capability_detail
from app.composer.metrics import metrics_store
from app.composer.security import redact_secrets, resolve_biqos_context
from app.composer.selector import compose_system
from app.composer.store import (
    build_composition_evidence,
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
    tantra_status = (
        "live_configured"
        if HttpTantraHandoffAdapter.from_env().handoff_url
        else "blocked_live_endpoint_unconfigured"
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
            "TANTRA / Workflow Executor": tantra_status,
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


@router.get("/metrics")
def composer_metrics():
    """Operational metrics and recent sanitized lifecycle events."""
    return metrics_store.snapshot()


@router.get("/integrations", response_model=list[IntegrationResult])
def composer_integrations():
    """Full Section 5 ecosystem integration status matrix (live vs blocked)."""
    return build_ecosystem_matrix()


@router.get("/mdu/summary")
def mdu_registry_summary():
    """Fetch live discovery and canonical artifact summaries from MDU Registry V1."""
    correlation_id = f"mdu-{uuid.uuid4().hex[:12]}"
    adapter = HttpMduAdapter.from_env()
    try:
        discovery = adapter.get_discovery_summary(correlation_id=correlation_id)
        artifacts = adapter.get_artifacts_summary(correlation_id=correlation_id)
    except RegistryUnavailableError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        )
    return {
        "correlation_id": correlation_id,
        "discovery_summary": discovery,
        "artifacts_summary": artifacts,
    }


@router.get("/kendra/summary")
def kendra_executive_summary(session: Session = Depends(get_session)):
    """Read-only executive status summary for Niyantran Kendra (Raj)."""
    records = session.exec(
        select(CompositionRecord).order_by(CompositionRecord.updated_at.desc())
    ).all()
    items = []
    for rec in records:
        rev = get_revision_or_404(session, rec.id, rec.current_version)  # type: ignore[arg-type]
        cfg = CompositionConfig.model_validate_json(rev.config_json)
        items.append(
            {
                "composition_id": rec.composition_uid,
                "title": rec.title,
                "version": rec.current_version,
                "tenant_id": rec.tenant_id,
                "validation_state": "valid" if cfg.is_valid else "invalid",
                "unresolved_dependencies_count": len(cfg.graph.unresolved_items),
                "ready_for_handoff": cfg.handoff_boundary.ready_for_handoff,
                "config_hash": cfg.config_hash,
                "updated_at": rec.updated_at.isoformat(),
            }
        )
    return {
        "service": "bhiv-sovereign-agent-composer",
        "authority_note": "Read-only status surface; Niyantran Kendra does not duplicate composition logic.",
        "total_compositions": len(items),
        "valid_compositions": sum(1 for i in items if i["validation_state"] == "valid"),
        "invalid_compositions": sum(1 for i in items if i["validation_state"] == "invalid"),
        "compositions": items,
        "integration_health": [r.model_dump(mode="json") for r in build_ecosystem_matrix()],
    }


@router.get("/pravah/telemetry")
def pravah_operational_telemetry():
    """Operational telemetry & correlated lifecycle events for Pravah (Rayyan / Alay)."""
    snap = metrics_store.snapshot()
    return {
        "service": "bhiv-sovereign-agent-composer",
        "health": "operational",
        "metrics": {
            k: v for k, v in snap.items() if k != "recent_events"
        },
        "lifecycle_events": snap["recent_events"],
        "ecosystem_status": [r.model_dump(mode="json") for r in build_ecosystem_matrix()],
    }


# ---------- Registry Snapshots & Discovery ----------
@router.post("/snapshots/sync-mdu", status_code=201)
def sync_mdu_artifacts_snapshot(
    snapshot_id: Optional[str] = Query(default=None),
    artifact_type: str = Query(default="CAPABILITY"),
    session: Session = Depends(get_session),
):
    """Fetch canonical artifacts from MDU /api/v1/artifacts/ and persist as a RegistrySnapshot."""
    correlation_id = f"mdu-sync-{uuid.uuid4().hex[:12]}"
    adapter = HttpMduAdapter.from_env()
    try:
        snapshot = adapter.fetch_capability_artifacts_snapshot(
            snapshot_id=snapshot_id,
            artifact_type=artifact_type,
            correlation_id=correlation_id,
        )
    except RegistryUnavailableError as exc:
        metrics_store.record_registry_sync(ok=False, correlation_id=correlation_id)
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        )
    rec = save_snapshot(session, snapshot)
    metrics_store.record_registry_sync(ok=True, correlation_id=correlation_id)
    return {
        "snapshot_id": rec.snapshot_id,
        "source": rec.source,
        "snapshot_hash": rec.snapshot_hash,
        "manifest_count": rec.manifest_count,
        "created_at": rec.created_at,
    }


@router.post("/snapshots/sync-bucket", status_code=201)
def sync_bucket_agents_snapshot(
    snapshot_id: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Fetch live registered BHIV agents from Bucket GET /agents and persist as a RegistrySnapshot."""
    correlation_id = f"bucket-sync-{uuid.uuid4().hex[:12]}"
    adapter = HttpBucketEvidenceAdapter.from_env()
    try:
        snapshot = adapter.fetch_agents_snapshot(
            snapshot_id=snapshot_id,
            correlation_id=correlation_id,
        )
    except RegistryUnavailableError as exc:
        metrics_store.record_registry_sync(ok=False, correlation_id=correlation_id)
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        )
    rec = save_snapshot(session, snapshot)
    metrics_store.record_registry_sync(ok=True, correlation_id=correlation_id)
    return {
        "snapshot_id": rec.snapshot_id,
        "source": rec.source,
        "snapshot_hash": rec.snapshot_hash,
        "manifest_count": rec.manifest_count,
        "created_at": rec.created_at,
    }


@router.post("/snapshots/sync", status_code=201)
def sync_live_snapshot(
    tenant_id: Optional[str] = Query(default=None),
    jurisdiction: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Fetch and persist the latest RegistrySnapshot from the live Capability Registry."""
    correlation_id = f"sync-{uuid.uuid4().hex[:12]}"
    adapter = HttpCapabilityRegistryAdapter.from_env()
    try:
        snapshot = adapter.fetch_snapshot(
            tenant_id=tenant_id,
            jurisdiction=jurisdiction,
            correlation_id=correlation_id,
        )
    except RegistryUnavailableError as exc:
        metrics_store.record_registry_sync(ok=False, correlation_id=correlation_id)
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        )
    rec = save_snapshot(session, snapshot)
    metrics_store.record_registry_sync(ok=True, correlation_id=correlation_id)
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
def compose(
    payload: ComposeRequest,
    request: Request,
    session: Session = Depends(get_session),
):
    """Run deterministic selection, dependency resolution, compatibility check, and graph/config generation."""
    started = perf_counter()
    policy, actor, auth_source = resolve_biqos_context(
        request, payload.policy_context, payload.actor
    )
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
        policy=policy,
        composition_id=payload.composition_id,
        version=target_version,
        actor=actor,
    )
    config.provenance["auth_source"] = auth_source
    config.provenance = redact_secrets(config.provenance)

    if payload.save:
        save_composition_revision(session, config, actor=actor)

    duration_ms = (perf_counter() - started) * 1000
    metrics_store.record_composition(
        is_valid=config.is_valid,
        duration_ms=duration_ms,
        correlation_id=str(config.provenance.get("correlation_id", "")),
        composition_id=config.composition_id,
        saved=payload.save,
    )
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
    request: Request,
    session: Session = Depends(get_session),
):
    started = perf_counter()
    record = get_composition_or_404(session, composition_uid)
    snapshot = get_snapshot_or_404(session, payload.snapshot_id)
    objective = payload.objective or ObjectiveSpec.model_validate_json(
        record.objective_json
    )
    base_policy = payload.policy_context or PolicyContext.model_validate_json(
        record.policy_json
    )
    policy, actor, auth_source = resolve_biqos_context(
        request, base_policy, payload.actor
    )
    next_version = record.current_version + 1
    config = compose_system(
        objective=objective,
        snapshot=snapshot,
        policy=policy,
        composition_id=composition_uid,
        version=next_version,
        actor=actor,
    )
    config.provenance["auth_source"] = auth_source
    config.provenance = redact_secrets(config.provenance)
    save_composition_revision(session, config, actor=actor)
    metrics_store.record_composition(
        is_valid=config.is_valid,
        duration_ms=(perf_counter() - started) * 1000,
        correlation_id=str(config.provenance.get("correlation_id", "")),
        composition_id=config.composition_id,
        saved=True,
    )
    return config


@router.post("/compositions/{composition_uid}/reproduce")
def reproduce(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Re-run composition from stored inputs + snapshot and verify hash equality."""
    result = reproduce_revision(session, composition_uid, version_number=version)
    metrics_store.record_reproduction(
        matched=bool(result["deterministic_match"]),
        correlation_id=str(result["config"].provenance.get("correlation_id", "")),
        composition_id=composition_uid,
    )
    return result


@router.get("/compositions/{composition_uid}/evidence")
def get_evidence(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Reconstruct lifecycle evidence and cryptographic hashes for a saved revision."""
    evidence = build_composition_evidence(
        session, composition_uid, version_number=version
    )
    correlation_id = str(
        evidence.get("provenance", {}).get("correlation_id", f"evd-{uuid.uuid4().hex[:8]}")
    )
    bucket_result = HttpBucketEvidenceAdapter.from_env().persist_evidence(
        evidence, correlation_id=correlation_id
    )
    return {
        **evidence,
        "bucket_persistence": bucket_result.model_dump(mode="json"),
    }


@router.post("/compositions/{composition_uid}/replay")
def replay_composition(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Replay historical composition lifecycle from stored evidence (does not grant legitimacy)."""
    evidence = build_composition_evidence(
        session, composition_uid, version_number=version
    )
    bucket_adapter = HttpBucketEvidenceAdapter.from_env()
    remote_replay: dict | IntegrationResult
    if bucket_adapter.bucket_url:
        try:
            remote_replay = bucket_adapter.validate_remote_replay(
                correlation_id=str(
                    evidence.get("provenance", {}).get("correlation_id", "")
                )
            )
        except RegistryUnavailableError as exc:
            remote_replay = {"status": "unavailable", "code": exc.code, "detail": exc.message}
    else:
        remote_replay = {
            "status": "blocked",
            "detail": "BUCKET_URL not configured; local hash verification completed.",
        }
    return {
        **evidence,
        "bucket_replay_validation": remote_replay,
        "replay_authority_note": "Replay reconstructs historical steps and verifies hashes; legitimacy remains governed by GC/MDU.",
    }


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
    return redact_secrets(config.model_dump(mode="json"))


@router.post("/compositions/{composition_uid}/handoff", response_model=IntegrationResult)
def handoff_to_tantra(
    composition_uid: str,
    version: Optional[int] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Validate hand-off boundary to TANTRA. Rejects invalid compositions and submits via adapter."""
    record = get_composition_or_404(session, composition_uid)
    ver = version or record.current_version
    rev = get_revision_or_404(session, record.id, ver)  # type: ignore[arg-type]
    config = CompositionConfig.model_validate_json(rev.config_json)
    correlation_id = str(
        config.provenance.get("correlation_id", f"handoff-{uuid.uuid4().hex[:8]}")
    )

    if not config.is_valid or not config.handoff_boundary.ready_for_handoff:
        metrics_store.record_handoff(
            status="rejected_invalid",
            correlation_id=correlation_id,
            composition_id=composition_uid,
        )
        raise HTTPException(
            status_code=422,
            detail={
                "error": "HANDOFF_BLOCKED",
                "message": "Invalid composition cannot be handed off to TANTRA.",
                "diagnostics": [d.model_dump(mode="json") for d in config.diagnostics],
            },
        )

    adapter = HttpTantraHandoffAdapter.from_env()
    result = adapter.submit_config(config, correlation_id=correlation_id)
    metrics_store.record_handoff(
        status=result.status,
        correlation_id=correlation_id,
        composition_id=composition_uid,
    )
    return result

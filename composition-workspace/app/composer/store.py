"""SQLite/SQLModel persistence, revision comparison, reproduction, and export."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException
from sqlmodel import Session, select

from app.composer.contracts import (
    CompositionConfig,
    ObjectiveSpec,
    PolicyContext,
    RegistrySnapshot,
    canonical_json_hash,
)
from app.composer.security import redact_secrets
from app.composer.selector import compose_system
from app.models import (
    CompositionRecord,
    CompositionRevision,
    RegistrySnapshotRecord,
)


def save_snapshot(session: Session, snapshot: RegistrySnapshot) -> RegistrySnapshotRecord:
    existing = session.exec(
        select(RegistrySnapshotRecord).where(
            RegistrySnapshotRecord.snapshot_id == snapshot.snapshot_id
        )
    ).first()
    snap_hash = snapshot.compute_hash()
    if existing:
        if existing.snapshot_hash != snap_hash:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Snapshot '{snapshot.snapshot_id}' already exists with a "
                    "different content hash; snapshots are immutable."
                ),
            )
        return existing

    rec = RegistrySnapshotRecord(
        snapshot_id=snapshot.snapshot_id,
        source=snapshot.source,
        snapshot_hash=snap_hash,
        manifest_count=len(snapshot.capabilities),
        payload_json=snapshot.model_dump_json(),
    )
    session.add(rec)
    session.commit()
    session.refresh(rec)
    return rec


def get_snapshot_or_404(session: Session, snapshot_id: str) -> RegistrySnapshot:
    rec = session.exec(
        select(RegistrySnapshotRecord).where(
            RegistrySnapshotRecord.snapshot_id == snapshot_id
        )
    ).first()
    if not rec:
        raise HTTPException(
            status_code=404, detail=f"Registry snapshot '{snapshot_id}' not found"
        )
    return RegistrySnapshot.model_validate_json(rec.payload_json)


def save_composition_revision(
    session: Session,
    config: CompositionConfig,
    *,
    actor: str = "system",
) -> tuple[CompositionRecord, CompositionRevision]:
    record = session.exec(
        select(CompositionRecord).where(
            CompositionRecord.composition_uid == config.composition_id
        )
    ).first()

    if record is None:
        record = CompositionRecord(
            composition_uid=config.composition_id,
            title=config.objective.title,
            objective_json=config.objective.model_dump_json(),
            policy_json=config.policy_context.model_dump_json(),
            current_version=1,
            latest_valid=config.is_valid,
            tenant_id=config.policy_context.tenant_id,
            actor=actor,
        )
        session.add(record)
        session.commit()
        session.refresh(record)
        version_num = 1
    else:
        version_num = record.current_version + 1
        record.current_version = version_num
        record.title = config.objective.title
        record.objective_json = config.objective.model_dump_json()
        record.policy_json = config.policy_context.model_dump_json()
        record.latest_valid = config.is_valid
        record.updated_at = datetime.utcnow()
        session.add(record)
        session.commit()
        session.refresh(record)

    # Ensure config version matches persisted revision number and recompute hash
    config.version = version_num
    revision = CompositionRevision(
        composition_id=record.id,  # type: ignore[arg-type]
        version_number=version_num,
        snapshot_id=config.registry_snapshot_id,
        snapshot_hash=config.snapshot_hash,
        config_hash=config.config_hash,
        graph_hash=config.graph.graph_hash,
        is_valid=config.is_valid,
        config_json=config.model_dump_json(),
        created_by=actor,
    )
    session.add(revision)
    session.commit()
    session.refresh(revision)
    return record, revision


def get_composition_or_404(
    session: Session, composition_uid: str
) -> CompositionRecord:
    record = session.exec(
        select(CompositionRecord).where(
            CompositionRecord.composition_uid == composition_uid
        )
    ).first()
    if not record:
        raise HTTPException(
            status_code=404, detail=f"Composition '{composition_uid}' not found"
        )
    return record


def get_revision_or_404(
    session: Session, composition_id: int, version_number: int
) -> CompositionRevision:
    rev = session.exec(
        select(CompositionRevision).where(
            CompositionRevision.composition_id == composition_id,
            CompositionRevision.version_number == version_number,
        )
    ).first()
    if not rev:
        raise HTTPException(
            status_code=404,
            detail=f"Revision v{version_number} not found for composition",
        )
    return rev


def reproduce_revision(
    session: Session, composition_uid: str, version_number: Optional[int] = None
) -> dict[str, Any]:
    record = get_composition_or_404(session, composition_uid)
    ver = version_number or record.current_version
    rev = get_revision_or_404(session, record.id, ver)  # type: ignore[arg-type]
    stored_config = CompositionConfig.model_validate_json(rev.config_json)
    snapshot = get_snapshot_or_404(session, rev.snapshot_id)

    reproduced = compose_system(
        objective=stored_config.objective,
        snapshot=snapshot,
        policy=stored_config.policy_context,
        composition_id=stored_config.composition_id,
        version=stored_config.version,
        actor=stored_config.provenance.get("actor", "system"),
    )

    return {
        "composition_id": composition_uid,
        "version": ver,
        "stored_config_hash": stored_config.config_hash,
        "reproduced_config_hash": reproduced.config_hash,
        "stored_graph_hash": stored_config.graph.graph_hash,
        "reproduced_graph_hash": reproduced.graph.graph_hash,
        "deterministic_match": (
            stored_config.config_hash == reproduced.config_hash
            and stored_config.graph.graph_hash == reproduced.graph.graph_hash
        ),
        "config": reproduced,
    }


def compare_revisions(
    session: Session, composition_uid: str, v1: int, v2: int
) -> dict[str, Any]:
    record = get_composition_or_404(session, composition_uid)
    rev1 = get_revision_or_404(session, record.id, v1)  # type: ignore[arg-type]
    rev2 = get_revision_or_404(session, record.id, v2)  # type: ignore[arg-type]

    cfg1 = CompositionConfig.model_validate_json(rev1.config_json)
    cfg2 = CompositionConfig.model_validate_json(rev2.config_json)

    caps1 = {c["capability_id"]: c["version"] for c in cfg1.selected_capabilities}
    caps2 = {c["capability_id"]: c["version"] for c in cfg2.selected_capabilities}

    added = sorted(set(caps2.keys()) - set(caps1.keys()))
    removed = sorted(set(caps1.keys()) - set(caps2.keys()))
    version_changes = {
        cid: {"from": caps1[cid], "to": caps2[cid]}
        for cid in sorted(set(caps1.keys()) & set(caps2.keys()))
        if caps1[cid] != caps2[cid]
    }

    return {
        "composition_id": composition_uid,
        "from_version": v1,
        "to_version": v2,
        "added_capabilities": added,
        "removed_capabilities": removed,
        "version_changes": version_changes,
        "graph_hash_changed": cfg1.graph.graph_hash != cfg2.graph.graph_hash,
        "config_hash_changed": cfg1.config_hash != cfg2.config_hash,
        "validity_changed": cfg1.is_valid != cfg2.is_valid,
        "from_valid": cfg1.is_valid,
        "to_valid": cfg2.is_valid,
    }


def render_readable_summary(config: CompositionConfig) -> str:
    lines = [
        f"# Composition Summary: {config.objective.title} ({config.composition_id} v{config.version})",
        f"- **Valid**: {config.is_valid}",
        f"- **Ready for TANTRA Hand-off**: {config.handoff_boundary.ready_for_handoff}",
        f"- **Execution Mode**: {config.handoff_boundary.execution_mode} (Composer does NOT execute)",
        f"- **Snapshot**: {config.registry_snapshot_id} (`{config.snapshot_hash[:12]}...`)",
        f"- **Config Hash**: `{config.config_hash}`",
        f"- **Graph Hash**: `{config.graph.graph_hash}`",
        "",
        "## Selected Capabilities",
    ]
    for cap in config.selected_capabilities:
        lines.append(
            f"- `{cap['capability_id']}` v{cap['version']} (layer: {cap['layer']}, owner: {cap['owner']})"
        )

    lines.append("")
    lines.append("## Execution Order (Topological)")
    lines.append(
        " -> ".join(config.graph.execution_order)
        if config.graph.execution_order
        else "Unavailable (unresolved cycle or empty graph)"
    )

    if config.diagnostics:
        lines.append("")
        lines.append("## Diagnostics")
        for diag in config.diagnostics:
            lines.append(
                f"- [{diag.severity.value.upper()}] `{diag.code.value}`: {diag.message}"
            )

    return "\n".join(lines)


def build_composition_evidence(
    session: Session, composition_uid: str, version_number: Optional[int] = None
) -> dict[str, Any]:
    """Reconstruct full composition lifecycle from stored evidence and verify hashes."""
    record = get_composition_or_404(session, composition_uid)
    ver = version_number or record.current_version
    rev = get_revision_or_404(session, record.id, ver)  # type: ignore[arg-type]
    stored_config = CompositionConfig.model_validate_json(rev.config_json)
    repro = reproduce_revision(session, composition_uid, version_number=ver)

    evidence_core = {
        "composition_id": composition_uid,
        "version": ver,
        "snapshot_id": stored_config.registry_snapshot_id,
        "snapshot_hash": stored_config.snapshot_hash,
        "graph_hash": stored_config.graph.graph_hash,
        "config_hash": stored_config.config_hash,
    }
    evidence_id = f"evd-{canonical_json_hash(evidence_core)[:16]}"

    lifecycle_steps = [
        {
            "step": "objective_defined",
            "correlation_id": stored_config.provenance.get("correlation_id"),
            "objective_id": stored_config.objective.objective_id,
            "title": stored_config.objective.title,
        },
        {
            "step": "snapshot_resolved",
            "snapshot_id": stored_config.registry_snapshot_id,
            "snapshot_hash": stored_config.snapshot_hash,
        },
        {
            "step": "capabilities_selected",
            "selected": stored_config.selected_capabilities,
            "decisions_count": len(stored_config.decisions),
        },
        {
            "step": "dependencies_and_compatibility_validated",
            "is_valid": stored_config.is_valid,
            "diagnostics": [d.model_dump(mode="json") for d in stored_config.diagnostics],
        },
        {
            "step": "graph_and_config_generated",
            "graph_hash": stored_config.graph.graph_hash,
            "config_hash": stored_config.config_hash,
            "execution_order": stored_config.graph.execution_order,
        },
        {
            "step": "handoff_boundary_evaluated",
            "ready_for_handoff": stored_config.handoff_boundary.ready_for_handoff,
            "composer_executes": stored_config.handoff_boundary.composer_executes,
        },
    ]

    return redact_secrets(
        {
            "evidence_id": evidence_id,
            "composition_id": composition_uid,
            "version": ver,
            "created_at": rev.created_at.isoformat(),
            "provenance": stored_config.provenance,
            "hash_verification": {
                "snapshot_hash": stored_config.snapshot_hash,
                "stored_graph_hash": repro["stored_graph_hash"],
                "reproduced_graph_hash": repro["reproduced_graph_hash"],
                "stored_config_hash": repro["stored_config_hash"],
                "reproduced_config_hash": repro["reproduced_config_hash"],
                "integrity_verified": repro["deterministic_match"],
            },
            "lifecycle_steps": lifecycle_steps,
        }
    )

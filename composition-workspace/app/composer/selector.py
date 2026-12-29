"""Deterministic capability selector and runtime configuration generator."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from app.composer.compatibility import validate_compatibility
from app.composer.contracts import (
    CapabilityManifest,
    CapabilityStatus,
    CompositionConfig,
    Diagnostic,
    DiagnosticSeverity,
    ErrorCode,
    HandoffBoundary,
    ObjectiveSpec,
    PolicyContext,
    RegistrySnapshot,
    SelectionDecision,
    canonical_json_hash,
)
from app.composer.dependency_engine import (
    build_composition_graph,
    parse_semver,
    resolve_dependencies,
)


def _tokenize(text: str) -> set[str]:
    return {
        tok.strip(".,:;!?()[]{}\"'").lower()
        for tok in text.split()
        if len(tok.strip(".,:;!?()[]{}\"'")) >= 3
    }


def compose_system(
    objective: ObjectiveSpec,
    snapshot: RegistrySnapshot,
    policy: PolicyContext,
    *,
    composition_id: Optional[str] = None,
    version: int = 1,
    actor: str = "system",
) -> CompositionConfig:
    """Deterministically select capabilities, resolve dependencies, validate, and build config."""
    comp_id = composition_id or f"comp-{canonical_json_hash({'obj': objective.model_dump(mode='json'), 'snap': snapshot.compute_hash()})[:12]}"
    correlation_id = objective.correlation_id or f"corr-{uuid.uuid4().hex[:12]}"
    snapshot_hash = snapshot.compute_hash()

    # Group by capability_id and sort versions descending so selection is deterministic
    by_id: dict[str, list[CapabilityManifest]] = defaultdict(list)
    for cap in snapshot.canonical_sorted_capabilities():
        by_id[cap.capability_id].append(cap)

    objective_tokens = _tokenize(f"{objective.title} {objective.description}")
    required_tags = {t.lower() for t in objective.required_tags}
    explicit_ids = set(objective.required_capabilities)

    primary_selected: list[CapabilityManifest] = []
    decisions: list[SelectionDecision] = []
    extra_diagnostics: list[Diagnostic] = []

    # Check if any explicitly requested capabilities do not exist in snapshot at all
    for req_id in sorted(explicit_ids):
        if req_id not in by_id:
            extra_diagnostics.append(
                Diagnostic(
                    code=ErrorCode.MISSING_DEPENDENCY,
                    severity=DiagnosticSeverity.error,
                    message=f"Explicitly requested capability '{req_id}' is not in registry snapshot.",
                    capability_id=req_id,
                )
            )

    for cap_id in sorted(by_id.keys()):
        versions = sorted(
            by_id[cap_id], key=lambda c: parse_semver(c.version), reverse=True
        )
        cap = versions[0]

        # Policy / status pre-checks
        if cap_id in policy.excluded_capability_ids:
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=False,
                    reason_code="POLICY_EXCLUDED",
                    explanation="Excluded by PolicyContext.excluded_capability_ids.",
                )
            )
            continue

        if policy.allowed_layers and cap.layer not in policy.allowed_layers:
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=False,
                    reason_code="LAYER_NOT_ALLOWED",
                    explanation=f"Layer '{cap.layer}' is not in PolicyContext.allowed_layers.",
                )
            )
            continue

        if cap.status == CapabilityStatus.unavailable:
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=False,
                    reason_code="UNAVAILABLE",
                    explanation="Capability status is 'unavailable'.",
                )
            )
            if cap_id in explicit_ids:
                extra_diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.UNAVAILABLE_CAPABILITY,
                        severity=DiagnosticSeverity.error,
                        message=f"Explicitly requested capability '{cap_id}' is unavailable.",
                        capability_id=cap_id,
                    )
                )
            continue

        if cap.status == CapabilityStatus.deprecated and not policy.allow_deprecated:
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=False,
                    reason_code="DEPRECATED",
                    explanation="Capability is deprecated and allow_deprecated=False.",
                )
            )
            if cap_id in explicit_ids:
                extra_diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.DEPRECATED_CAPABILITY,
                        severity=DiagnosticSeverity.error,
                        message=f"Explicitly requested capability '{cap_id}' is deprecated.",
                        capability_id=cap_id,
                    )
                )
            continue

        # Objective matching
        cap_tags = {t.lower() for t in cap.tags}
        cap_tokens = _tokenize(f"{cap.name} {cap.purpose} {' '.join(cap.tags)}")
        matched_tags = sorted(required_tags & cap_tags)
        matched_tokens = sorted(objective_tokens & cap_tokens)

        if cap_id in explicit_ids:
            primary_selected.append(cap)
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=True,
                    reason_code="EXPLICIT_REQUEST",
                    explanation="Explicitly requested in ObjectiveSpec.required_capabilities.",
                )
            )
        elif objective.target_layer and cap.layer != objective.target_layer:
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=False,
                    reason_code="LAYER_MISMATCH",
                    explanation=f"Layer '{cap.layer}' does not match target_layer '{objective.target_layer}'.",
                )
            )
        elif matched_tags or (not required_tags and not explicit_ids and matched_tokens):
            primary_selected.append(cap)
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=True,
                    reason_code="OBJECTIVE_MATCH",
                    explanation=(
                        f"Matched objective tags={matched_tags}, keywords={matched_tokens}."
                    ),
                )
            )
        else:
            decisions.append(
                SelectionDecision(
                    capability_id=cap.capability_id,
                    version=cap.version,
                    selected=False,
                    reason_code="NO_OBJECTIVE_MATCH",
                    explanation="Did not match required tags or objective keywords.",
                )
            )

    if not primary_selected and not extra_diagnostics:
        extra_diagnostics.append(
            Diagnostic(
                code=ErrorCode.NO_ELIGIBLE_CAPABILITIES,
                severity=DiagnosticSeverity.error,
                message="No eligible capabilities matched the objective and policy context.",
            )
        )

    resolution = resolve_dependencies(primary_selected, snapshot, policy)
    all_diagnostics = extra_diagnostics + resolution.diagnostics
    is_valid, validated_diagnostics = validate_compatibility(
        resolution.resolved_manifests, policy, all_diagnostics
    )
    graph = build_composition_graph(resolution)

    selected_caps_summary = [
        {
            "capability_id": cap.capability_id,
            "version": cap.version,
            "layer": cap.layer,
            "owner": cap.owner,
        }
        for cap in sorted(
            resolution.resolved_manifests.values(),
            key=lambda c: (c.capability_id, c.version),
        )
    ]

    contracts_section = {
        "interfaces": {
            cap.capability_id: [i.model_dump(mode="json") for i in cap.interfaces]
            for cap in sorted(
                resolution.resolved_manifests.values(),
                key=lambda c: c.capability_id,
            )
        },
        "authority_limits": {
            cap.capability_id: cap.authority_limits.model_dump(mode="json")
            for cap in sorted(
                resolution.resolved_manifests.values(),
                key=lambda c: c.capability_id,
            )
        },
    }

    deterministic_payload = {
        "composition_id": comp_id,
        "version": version,
        "objective": objective.model_dump(mode="json", exclude={"correlation_id"}),
        "policy_context": policy.model_dump(mode="json"),
        "registry_snapshot_id": snapshot.snapshot_id,
        "snapshot_hash": snapshot_hash,
        "selected_capabilities": selected_caps_summary,
        "graph_hash": graph.graph_hash,
        "contracts": contracts_section,
        "is_valid": is_valid,
    }
    config_hash = canonical_json_hash(deterministic_payload)

    provenance = {
        "composer_service": "bhiv-sovereign-agent-composer",
        "composer_version": "1.0.0",
        "correlation_id": correlation_id,
        "actor": actor,
        "tenant_id": policy.tenant_id,
        "jurisdiction": policy.jurisdiction,
        "registry_source": snapshot.source,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    return CompositionConfig(
        composition_id=comp_id,
        version=version,
        objective=objective,
        policy_context=policy,
        registry_snapshot_id=snapshot.snapshot_id,
        snapshot_hash=snapshot_hash,
        selected_capabilities=selected_caps_summary,
        graph=graph,
        contracts=contracts_section,
        provenance=provenance,
        handoff_boundary=HandoffBoundary(ready_for_handoff=is_valid),
        is_valid=is_valid,
        diagnostics=validated_diagnostics,
        decisions=decisions,
        config_hash=config_hash,
    )

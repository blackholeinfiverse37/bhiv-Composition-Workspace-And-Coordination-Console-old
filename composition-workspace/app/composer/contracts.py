"""Canonical contracts, runtime identity, and ecosystem boundary models.

Implements Rhugved's core contract layer:
- Runtime Identity Card & explicit authority boundaries
- Authoritative Capability Manifest & Registry Snapshot schemas
- Policy Context, Objective Spec, Diagnostics, and Composition Config schemas
- Ecosystem Integration Ports (explicitly reporting unavailable/blocked live endpoints)
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional, Protocol

from pydantic import BaseModel, Field


def canonical_json_hash(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest over JSON-serializable data."""
    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class CapabilityStatus(str, Enum):
    active = "active"
    deprecated = "deprecated"
    unavailable = "unavailable"


class DiagnosticSeverity(str, Enum):
    error = "error"
    warning = "warning"
    info = "info"


class ErrorCode(str, Enum):
    MISSING_DEPENDENCY = "MISSING_DEPENDENCY"
    CYCLIC_DEPENDENCY = "CYCLIC_DEPENDENCY"
    VERSION_INCOMPATIBLE = "VERSION_INCOMPATIBLE"
    SCHEMA_INCOMPATIBLE = "SCHEMA_INCOMPATIBLE"
    DEPRECATED_CAPABILITY = "DEPRECATED_CAPABILITY"
    UNAVAILABLE_CAPABILITY = "UNAVAILABLE_CAPABILITY"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TENANT_BOUNDARY_VIOLATION = "TENANT_BOUNDARY_VIOLATION"
    CONFLICTING_CAPABILITY = "CONFLICTING_CAPABILITY"
    RUNTIME_CONSTRAINT_VIOLATION = "RUNTIME_CONSTRAINT_VIOLATION"
    NO_ELIGIBLE_CAPABILITIES = "NO_ELIGIBLE_CAPABILITIES"
    HANDOFF_BLOCKED = "HANDOFF_BLOCKED"
    REGISTRY_UNAVAILABLE = "REGISTRY_UNAVAILABLE"


class RuntimeIdentityCard(BaseModel):
    """Constitutional runtime identity and authority boundaries for Agent Composer."""

    service_id: str = "bhiv-sovereign-agent-composer"
    name: str = "BHIV Sovereign Agent Composer (Agent Selector Layer)"
    version: str = "1.0.0"
    owner: str = "Rhugved Chavan"
    role: str = "pre_execution_composition_layer"
    authority_owned: list[str] = Field(
        default_factory=lambda: [
            "capability_discovery_from_authoritative_snapshot",
            "deterministic_capability_selection",
            "transitive_dependency_resolution",
            "compatibility_and_policy_validation",
            "composition_graph_generation",
            "versioned_runtime_configuration_export",
        ]
    )
    authority_not_owned: dict[str, str] = Field(
        default_factory=lambda: {
            "workflow_execution": "TANTRA / Workflow Executor",
            "strategy": "TMS",
            "governance_approval": "GC",
            "canonical_schemas_and_provenance": "MDU",
            "authoritative_capability_registry": "Capability Registry / Agent Fabric",
            "canonical_evidence_and_replay": "Bucket + Replay",
            "observability_and_telemetry": "InsightFlow + Pravah",
            "executive_control_ui": "Niyantran Kendra",
        }
    )
    non_goals: list[str] = Field(
        default_factory=lambda: [
            "No autonomous workflow execution",
            "No LLM/chatbot reasoning brain",
            "No silent permission granting or governance decisions",
            "No shadow capability registry",
        ]
    )


class InterfaceContract(BaseModel):
    name: str
    kind: Literal["api", "event", "schema"] = "api"
    version: str
    schema_ref: Optional[str] = None


class DependencySpec(BaseModel):
    capability_id: str
    version_constraint: str = ">=0.0.0"
    required_interface: Optional[str] = None
    required_interface_version: Optional[str] = None
    optional: bool = False


class AuthorityLimits(BaseModel):
    owned_actions: list[str] = Field(default_factory=list)
    prohibited_actions: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    allowed_tenants: list[str] = Field(default_factory=list)
    allowed_jurisdictions: list[str] = Field(default_factory=list)


class CapabilityManifest(BaseModel):
    """Authoritative manifest for a registered BHIV agent or capability."""

    capability_id: str
    name: str
    owner: str
    layer: str
    purpose: str
    version: str
    status: CapabilityStatus = CapabilityStatus.active
    interfaces: list[InterfaceContract] = Field(default_factory=list)
    dependencies: list[DependencySpec] = Field(default_factory=list)
    conflicts_with: list[str] = Field(default_factory=list)
    runtime_constraints: dict[str, Any] = Field(default_factory=dict)
    authority_limits: AuthorityLimits = Field(default_factory=AuthorityLimits)
    tags: list[str] = Field(default_factory=list)
    provenance_source: str = "authoritative_registry_snapshot"


class RegistrySnapshot(BaseModel):
    """Immutable, hashable snapshot of authoritative capability manifests."""

    snapshot_id: str
    source: str = "authoritative_registry"
    captured_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    capabilities: list[CapabilityManifest] = Field(default_factory=list)

    def canonical_sorted_capabilities(self) -> list[CapabilityManifest]:
        return sorted(
            self.capabilities,
            key=lambda cap: (cap.capability_id, cap.version),
        )

    def compute_hash(self) -> str:
        payload = {
            "snapshot_id": self.snapshot_id,
            "source": self.source,
            "capabilities": [
                cap.model_dump(mode="json")
                for cap in self.canonical_sorted_capabilities()
            ],
        }
        return canonical_json_hash(payload)


class PolicyContext(BaseModel):
    tenant_id: str = "default"
    jurisdiction: str = "global"
    granted_permissions: list[str] = Field(default_factory=list)
    allowed_layers: list[str] = Field(default_factory=list)
    excluded_capability_ids: list[str] = Field(default_factory=list)
    allow_deprecated: bool = False


class ObjectiveSpec(BaseModel):
    objective_id: str = "obj-default"
    title: str
    description: str = ""
    required_tags: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    target_layer: Optional[str] = None
    correlation_id: Optional[str] = None


class Diagnostic(BaseModel):
    code: ErrorCode
    severity: DiagnosticSeverity
    message: str
    capability_id: Optional[str] = None
    related_capability_id: Optional[str] = None
    details: dict[str, Any] = Field(default_factory=dict)


class SelectionDecision(BaseModel):
    capability_id: str
    version: str
    selected: bool
    reason_code: str
    explanation: str


class GraphNode(BaseModel):
    capability_id: str
    version: str
    name: str
    layer: str
    owner: str
    status: CapabilityStatus
    selection_role: Literal["primary", "transitive_dependency"]


class GraphEdge(BaseModel):
    source: str
    target: str
    rationale: str
    version_constraint: str
    optional: bool = False


class CompositionGraph(BaseModel):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    execution_order: list[str] = Field(default_factory=list)
    unresolved_items: list[Diagnostic] = Field(default_factory=list)
    graph_hash: str = ""


class HandoffBoundary(BaseModel):
    execution_mode: Literal["pre_execution_only"] = "pre_execution_only"
    target_executor: str = "TANTRA"
    composer_executes: Literal[False] = False
    ready_for_handoff: bool


class CompositionConfig(BaseModel):
    """Schema-validated, deterministic runtime configuration for TANTRA hand-off."""

    composition_id: str
    version: int
    composer_version: str = "1.0.0"
    objective: ObjectiveSpec
    policy_context: PolicyContext
    registry_snapshot_id: str
    snapshot_hash: str
    selected_capabilities: list[dict[str, str]]
    graph: CompositionGraph
    contracts: dict[str, Any]
    provenance: dict[str, Any]
    handoff_boundary: HandoffBoundary
    is_valid: bool
    diagnostics: list[Diagnostic] = Field(default_factory=list)
    decisions: list[SelectionDecision] = Field(default_factory=list)
    config_hash: str = ""


class IntegrationResult(BaseModel):
    """Explicit outcome for ecosystem integration calls (never fabricated)."""

    integration: str
    status: Literal["live", "blocked", "unavailable"]
    owner: str
    missing_contract: Optional[str] = None
    detail: str
    reference_id: Optional[str] = None


class TantraHandoffPort(Protocol):
    """Port for handing off validated CompositionConfig to TANTRA."""

    def submit_config(
        self, config: CompositionConfig, correlation_id: str
    ) -> IntegrationResult: ...


class UnconfiguredTantraHandoffAdapter:
    """Default adapter when live TANTRA endpoint is not configured/available."""

    def submit_config(
        self, config: CompositionConfig, correlation_id: str
    ) -> IntegrationResult:
        return IntegrationResult(
            integration="TANTRA / Workflow Executor",
            status="blocked",
            owner="TANTRA / BIQOS Runtime Owners",
            missing_contract="Live TANTRA hand-off endpoint URL and auth token not configured",
            detail=(
                f"Composition '{config.composition_id}' v{config.version} "
                f"(config_hash={config.config_hash[:12]}...) is validated for hand-off, "
                "but live TANTRA endpoint is unavailable in this environment."
            ),
        )

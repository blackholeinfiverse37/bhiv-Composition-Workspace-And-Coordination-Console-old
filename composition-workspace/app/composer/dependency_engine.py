"""Deterministic transitive dependency resolution and composition graph builder."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from app.composer.contracts import (
    CapabilityManifest,
    CapabilityStatus,
    CompositionGraph,
    Diagnostic,
    DiagnosticSeverity,
    ErrorCode,
    GraphEdge,
    GraphNode,
    PolicyContext,
    RegistrySnapshot,
    canonical_json_hash,
)

_SEMVER_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$")


def parse_semver(version: str) -> tuple[int, int, int]:
    """Parse a semantic version string into a comparable (major, minor, patch) tuple."""
    match = _SEMVER_RE.match(version.strip())
    if not match:
        raise ValueError(f"Invalid semantic version: '{version}'")
    major = int(match.group(1))
    minor = int(match.group(2) or 0)
    patch = int(match.group(3) or 0)
    return (major, minor, patch)


def satisfies_constraint(version: str, constraint: str) -> bool:
    """Evaluate a comma-separated semver constraint (e.g. '>=1.0.0,<2.0.0', '^1.2.0')."""
    if not constraint or constraint.strip() == "*":
        return True
    v = parse_semver(version)
    clauses = [c.strip() for c in constraint.split(",") if c.strip()]
    for clause in clauses:
        if clause.startswith("^"):
            base = parse_semver(clause[1:])
            upper = (base[0] + 1, 0, 0)
            if not (base <= v < upper):
                return False
        elif clause.startswith(">="):
            if not (v >= parse_semver(clause[2:])):
                return False
        elif clause.startswith("<="):
            if not (v <= parse_semver(clause[2:])):
                return False
        elif clause.startswith("!="):
            if not (v != parse_semver(clause[2:])):
                return False
        elif clause.startswith("=="):
            if not (v == parse_semver(clause[2:])):
                return False
        elif clause.startswith(">"):
            if not (v > parse_semver(clause[1:])):
                return False
        elif clause.startswith("<"):
            if not (v < parse_semver(clause[1:])):
                return False
        else:
            if not (v == parse_semver(clause)):
                return False
    return True


def _pick_best_version(
    candidates: list[CapabilityManifest],
    constraint: str,
    allow_deprecated: bool,
) -> tuple[Optional[CapabilityManifest], Optional[ErrorCode]]:
    """Deterministically pick the highest compatible version from candidates."""
    compatible: list[CapabilityManifest] = []
    for cap in candidates:
        try:
            if satisfies_constraint(cap.version, constraint):
                compatible.append(cap)
        except ValueError:
            continue

    if not compatible:
        return None, ErrorCode.VERSION_INCOMPATIBLE

    compatible.sort(key=lambda c: parse_semver(c.version), reverse=True)
    active = [c for c in compatible if c.status == CapabilityStatus.active]
    if active:
        return active[0], None

    if allow_deprecated:
        deprecated = [c for c in compatible if c.status == CapabilityStatus.deprecated]
        if deprecated:
            return deprecated[0], None

    if any(c.status == CapabilityStatus.deprecated for c in compatible):
        return None, ErrorCode.DEPRECATED_CAPABILITY
    return None, ErrorCode.UNAVAILABLE_CAPABILITY


@dataclass
class DependencyResolutionResult:
    resolved_manifests: dict[str, CapabilityManifest] = field(default_factory=dict)
    primary_ids: set[str] = field(default_factory=set)
    edges: list[GraphEdge] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)


def resolve_dependencies(
    primary_manifests: list[CapabilityManifest],
    snapshot: RegistrySnapshot,
    policy: PolicyContext,
) -> DependencyResolutionResult:
    """Resolve transitive dependencies deterministically without silently dropping any."""
    by_id: dict[str, list[CapabilityManifest]] = defaultdict(list)
    for cap in snapshot.canonical_sorted_capabilities():
        by_id[cap.capability_id].append(cap)

    result = DependencyResolutionResult()
    for cap in sorted(primary_manifests, key=lambda c: (c.capability_id, c.version)):
        result.primary_ids.add(cap.capability_id)
        result.resolved_manifests[cap.capability_id] = cap

    visited: set[str] = set()
    active_stack: list[str] = []

    def dfs(cap: CapabilityManifest) -> None:
        if cap.capability_id in visited:
            return
        active_stack.append(cap.capability_id)

        deps = sorted(cap.dependencies, key=lambda d: d.capability_id)
        for dep in deps:
            if dep.capability_id in active_stack:
                cycle_start = active_stack.index(dep.capability_id)
                cycle_path = active_stack[cycle_start:] + [dep.capability_id]
                result.diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.CYCLIC_DEPENDENCY,
                        severity=DiagnosticSeverity.error,
                        message=f"Cyclic dependency detected: {' -> '.join(cycle_path)}",
                        capability_id=cap.capability_id,
                        related_capability_id=dep.capability_id,
                        details={"cycle": cycle_path},
                    )
                )
                result.edges.append(
                    GraphEdge(
                        source=cap.capability_id,
                        target=dep.capability_id,
                        rationale=f"Cyclic dependency from {cap.capability_id}@{cap.version}",
                        version_constraint=dep.version_constraint,
                        optional=dep.optional,
                    )
                )
                continue

            candidates = by_id.get(dep.capability_id, [])
            if not candidates:
                result.diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.MISSING_DEPENDENCY,
                        severity=(
                            DiagnosticSeverity.warning
                            if dep.optional
                            else DiagnosticSeverity.error
                        ),
                        message=(
                            f"Capability '{cap.capability_id}' requires missing "
                            f"dependency '{dep.capability_id}' ({dep.version_constraint})."
                        ),
                        capability_id=cap.capability_id,
                        related_capability_id=dep.capability_id,
                        details={
                            "version_constraint": dep.version_constraint,
                            "optional": dep.optional,
                        },
                    )
                )
                continue

            chosen, err_code = _pick_best_version(
                candidates, dep.version_constraint, policy.allow_deprecated
            )
            if chosen is None and err_code is not None:
                result.diagnostics.append(
                    Diagnostic(
                        code=err_code,
                        severity=(
                            DiagnosticSeverity.warning
                            if dep.optional
                            else DiagnosticSeverity.error
                        ),
                        message=(
                            f"Dependency '{dep.capability_id}' for '{cap.capability_id}' "
                            f"failed resolution ({err_code.value}) for constraint '{dep.version_constraint}'."
                        ),
                        capability_id=cap.capability_id,
                        related_capability_id=dep.capability_id,
                        details={
                            "version_constraint": dep.version_constraint,
                            "available_versions": [
                                {"version": c.version, "status": c.status.value}
                                for c in candidates
                            ],
                        },
                    )
                )
                continue

            assert chosen is not None
            if dep.capability_id in result.resolved_manifests:
                existing = result.resolved_manifests[dep.capability_id]
                if not satisfies_constraint(existing.version, dep.version_constraint):
                    result.diagnostics.append(
                        Diagnostic(
                            code=ErrorCode.VERSION_INCOMPATIBLE,
                            severity=DiagnosticSeverity.error,
                            message=(
                                f"Version conflict for '{dep.capability_id}': "
                                f"selected {existing.version}, but '{cap.capability_id}' "
                                f"requires '{dep.version_constraint}'."
                            ),
                            capability_id=cap.capability_id,
                            related_capability_id=dep.capability_id,
                            details={
                                "selected_version": existing.version,
                                "required_constraint": dep.version_constraint,
                            },
                        )
                    )
                    continue
            else:
                result.resolved_manifests[dep.capability_id] = chosen

            result.edges.append(
                GraphEdge(
                    source=cap.capability_id,
                    target=chosen.capability_id,
                    rationale=f"Required by {cap.capability_id}@{cap.version}",
                    version_constraint=dep.version_constraint,
                    optional=dep.optional,
                )
            )
            dfs(chosen)

        active_stack.pop()
        visited.add(cap.capability_id)

    for cap in sorted(primary_manifests, key=lambda c: c.capability_id):
        dfs(cap)

    return result


def build_composition_graph(resolution: DependencyResolutionResult) -> CompositionGraph:
    """Build a deterministic directed CompositionGraph with topological execution order."""
    nodes = [
        GraphNode(
            capability_id=cap.capability_id,
            version=cap.version,
            name=cap.name,
            layer=cap.layer,
            owner=cap.owner,
            status=cap.status,
            selection_role=(
                "primary"
                if cap.capability_id in resolution.primary_ids
                else "transitive_dependency"
            ),
        )
        for cap in sorted(
            resolution.resolved_manifests.values(),
            key=lambda c: (c.capability_id, c.version),
        )
    ]

    edges = sorted(
        resolution.edges,
        key=lambda e: (e.source, e.target, e.version_constraint),
    )

    # Topological sort: dependencies (targets) execute before dependents (sources)
    node_ids = [n.capability_id for n in nodes]
    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    dependents_of: dict[str, list[str]] = defaultdict(list)

    for edge in edges:
        if edge.source in in_degree and edge.target in in_degree:
            dependents_of[edge.target].append(edge.source)
            in_degree[edge.source] += 1

    ready = sorted([nid for nid, deg in in_degree.items() if deg == 0])
    execution_order: list[str] = []
    while ready:
        current = ready.pop(0)
        execution_order.append(current)
        for dep_parent in sorted(dependents_of[current]):
            in_degree[dep_parent] -= 1
            if in_degree[dep_parent] == 0:
                ready.append(dep_parent)
                ready.sort()

    has_cycle = any(
        d.code == ErrorCode.CYCLIC_DEPENDENCY for d in resolution.diagnostics
    )
    if len(execution_order) != len(node_ids) or has_cycle:
        execution_order = []

    unresolved = [
        d for d in resolution.diagnostics if d.severity == DiagnosticSeverity.error
    ]

    graph_payload = {
        "nodes": [n.model_dump(mode="json") for n in nodes],
        "edges": [e.model_dump(mode="json") for e in edges],
        "execution_order": execution_order,
        "unresolved_items": [u.model_dump(mode="json") for u in unresolved],
    }

    return CompositionGraph(
        nodes=nodes,
        edges=edges,
        execution_order=execution_order,
        unresolved_items=unresolved,
        graph_hash=canonical_json_hash(graph_payload),
    )

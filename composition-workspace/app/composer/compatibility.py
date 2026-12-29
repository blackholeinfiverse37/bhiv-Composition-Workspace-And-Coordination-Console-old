"""Compatibility, interface/schema, permission, and tenant/jurisdiction validator."""

from __future__ import annotations

from app.composer.contracts import (
    CapabilityManifest,
    Diagnostic,
    DiagnosticSeverity,
    ErrorCode,
    PolicyContext,
)
from app.composer.dependency_engine import satisfies_constraint


def validate_compatibility(
    resolved_manifests: dict[str, CapabilityManifest],
    policy: PolicyContext,
    existing_diagnostics: list[Diagnostic],
) -> tuple[bool, list[Diagnostic]]:
    """Validate interfaces, permissions, tenant/jurisdiction boundaries, and conflicts."""
    diagnostics: list[Diagnostic] = list(existing_diagnostics)
    resolved_ids = set(resolved_manifests.keys())

    for cap_id in sorted(resolved_ids):
        cap = resolved_manifests[cap_id]

        # 1. Tenant boundary check
        if (
            cap.authority_limits.allowed_tenants
            and policy.tenant_id not in cap.authority_limits.allowed_tenants
        ):
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.TENANT_BOUNDARY_VIOLATION,
                    severity=DiagnosticSeverity.error,
                    message=(
                        f"Capability '{cap.capability_id}' is not permitted for "
                        f"tenant '{policy.tenant_id}'."
                    ),
                    capability_id=cap.capability_id,
                    details={
                        "tenant_id": policy.tenant_id,
                        "allowed_tenants": cap.authority_limits.allowed_tenants,
                    },
                )
            )

        # 2. Jurisdiction boundary check
        if (
            cap.authority_limits.allowed_jurisdictions
            and policy.jurisdiction not in cap.authority_limits.allowed_jurisdictions
        ):
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.TENANT_BOUNDARY_VIOLATION,
                    severity=DiagnosticSeverity.error,
                    message=(
                        f"Capability '{cap.capability_id}' is not permitted in "
                        f"jurisdiction '{policy.jurisdiction}'."
                    ),
                    capability_id=cap.capability_id,
                    details={
                        "jurisdiction": policy.jurisdiction,
                        "allowed_jurisdictions": cap.authority_limits.allowed_jurisdictions,
                    },
                )
            )

        # 3. Permission check
        missing_perms = sorted(
            set(cap.authority_limits.required_permissions)
            - set(policy.granted_permissions)
        )
        if missing_perms:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.PERMISSION_DENIED,
                    severity=DiagnosticSeverity.error,
                    message=(
                        f"Capability '{cap.capability_id}' requires permissions "
                        f"{missing_perms} not granted in policy context."
                    ),
                    capability_id=cap.capability_id,
                    details={"missing_permissions": missing_perms},
                )
            )

        # 4. Declared conflicts_with check
        for conflict_id in sorted(cap.conflicts_with):
            if conflict_id in resolved_ids:
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.CONFLICTING_CAPABILITY,
                        severity=DiagnosticSeverity.error,
                        message=(
                            f"Capability '{cap.capability_id}' declares conflict "
                            f"with '{conflict_id}'."
                        ),
                        capability_id=cap.capability_id,
                        related_capability_id=conflict_id,
                    )
                )

        # 5. Interface / schema version compatibility on dependencies
        for dep in sorted(cap.dependencies, key=lambda d: d.capability_id):
            if not dep.required_interface or dep.capability_id not in resolved_manifests:
                continue
            target = resolved_manifests[dep.capability_id]
            iface = next(
                (i for i in target.interfaces if i.name == dep.required_interface),
                None,
            )
            if iface is None:
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.SCHEMA_INCOMPATIBLE,
                        severity=DiagnosticSeverity.error,
                        message=(
                            f"Capability '{cap.capability_id}' requires interface "
                            f"'{dep.required_interface}' on '{target.capability_id}', "
                            "which is not exposed."
                        ),
                        capability_id=cap.capability_id,
                        related_capability_id=target.capability_id,
                    )
                )
            elif dep.required_interface_version and not satisfies_constraint(
                iface.version, dep.required_interface_version
            ):
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.SCHEMA_INCOMPATIBLE,
                        severity=DiagnosticSeverity.error,
                        message=(
                            f"Interface '{iface.name}' on '{target.capability_id}' "
                            f"has version '{iface.version}', incompatible with "
                            f"'{dep.required_interface_version}' required by '{cap.capability_id}'."
                        ),
                        capability_id=cap.capability_id,
                        related_capability_id=target.capability_id,
                        details={
                            "interface": iface.name,
                            "actual_version": iface.version,
                            "required_version": dep.required_interface_version,
                        },
                    )
                )

    # 6. Runtime constraint consistency check (e.g. exclusive runtime_mode)
    seen_modes: dict[str, tuple[str, str]] = {}
    for cap_id in sorted(resolved_ids):
        cap = resolved_manifests[cap_id]
        mode = cap.runtime_constraints.get("exclusive_runtime_mode")
        if mode:
            for prev_mode, (prev_id, _) in seen_modes.items():
                if prev_mode != mode:
                    diagnostics.append(
                        Diagnostic(
                            code=ErrorCode.RUNTIME_CONSTRAINT_VIOLATION,
                            severity=DiagnosticSeverity.error,
                            message=(
                                f"Runtime mode conflict: '{cap_id}' requires '{mode}', "
                                f"but '{prev_id}' requires '{prev_mode}'."
                            ),
                            capability_id=cap_id,
                            related_capability_id=prev_id,
                        )
                    )
            seen_modes[mode] = (cap_id, mode)

    is_valid = not any(d.severity == DiagnosticSeverity.error for d in diagnostics)
    return is_valid, diagnostics

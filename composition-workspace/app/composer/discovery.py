"""Authoritative capability discovery over a RegistrySnapshot."""

from __future__ import annotations

from typing import Optional

from app.composer.contracts import (
    CapabilityManifest,
    CapabilityStatus,
    RegistrySnapshot,
)


def discover_capabilities(
    snapshot: RegistrySnapshot,
    *,
    query: Optional[str] = None,
    layer: Optional[str] = None,
    owner: Optional[str] = None,
    status: Optional[CapabilityStatus] = None,
    tag: Optional[str] = None,
    tenant_id: Optional[str] = None,
    jurisdiction: Optional[str] = None,
) -> list[CapabilityManifest]:
    """Deterministically search and filter capabilities in a RegistrySnapshot."""
    results: list[CapabilityManifest] = []
    q = query.strip().lower() if query else None
    tag_l = tag.strip().lower() if tag else None

    for cap in snapshot.canonical_sorted_capabilities():
        if layer and cap.layer.lower() != layer.strip().lower():
            continue
        if owner and owner.strip().lower() not in cap.owner.lower():
            continue
        if status and cap.status != status:
            continue
        if tag_l and not any(t.lower() == tag_l for t in cap.tags):
            continue
        if (
            tenant_id
            and cap.authority_limits.allowed_tenants
            and tenant_id not in cap.authority_limits.allowed_tenants
        ):
            continue
        if (
            jurisdiction
            and cap.authority_limits.allowed_jurisdictions
            and jurisdiction not in cap.authority_limits.allowed_jurisdictions
        ):
            continue
        if q:
            haystack = " ".join(
                [
                    cap.capability_id,
                    cap.name,
                    cap.purpose,
                    cap.layer,
                    cap.owner,
                    " ".join(cap.tags),
                    " ".join(i.name for i in cap.interfaces),
                ]
            ).lower()
            if q not in haystack:
                continue
        results.append(cap)

    return results


def get_capability_detail(
    snapshot: RegistrySnapshot,
    capability_id: str,
    version: Optional[str] = None,
) -> Optional[CapabilityManifest]:
    """Return a specific capability manifest (latest active/sorted if version omitted)."""
    matches = [
        cap
        for cap in snapshot.canonical_sorted_capabilities()
        if cap.capability_id == capability_id
    ]
    if not matches:
        return None
    if version:
        for cap in matches:
            if cap.version == version:
                return cap
        return None
    return matches[-1]

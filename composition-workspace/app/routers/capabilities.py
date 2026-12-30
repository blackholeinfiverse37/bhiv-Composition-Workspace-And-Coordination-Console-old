from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.capability_discovery import (
    CapabilityDetails,
    CapabilitySnapshot,
    CapabilitySummary,
    search_capabilities,
)
from app.composer.adapters import (
    HttpCapabilityRegistryAdapter,
    RegistryUnavailableError,
)
from app.composer.contracts import RegistrySnapshot


router = APIRouter(prefix="/api/composer/capabilities", tags=["Composer"])


def _to_capability_snapshot(reg: RegistrySnapshot) -> CapabilitySnapshot:
    summaries = []
    for cap in reg.canonical_sorted_capabilities():
        summaries.append(
            CapabilitySummary(
                capability_id=cap.capability_id,
                name=cap.name,
                version=cap.version,
                owner=cap.owner,
                layer=cap.layer,
                purpose=cap.purpose,
                status=cap.status.value,
                details=CapabilityDetails(
                    inputs=tuple(
                        i.name for i in cap.interfaces if i.kind in {"api", "schema"}
                    )
                    or None,
                    outputs=tuple(
                        i.name for i in cap.interfaces if i.kind == "event"
                    )
                    or None,
                    dependencies=tuple(d.capability_id for d in cap.dependencies)
                    or None,
                    authority_limits=tuple(cap.authority_limits.owned_actions)
                    or None,
                    health=cap.status.value,
                ),
            )
        )
    return CapabilitySnapshot(snapshot_id=reg.snapshot_id, capabilities=tuple(summaries))


def get_authorized_snapshot() -> CapabilitySnapshot:
    """Fetch an authorized snapshot from the live Capability Registry adapter."""
    adapter = HttpCapabilityRegistryAdapter.from_env()
    try:
        reg_snapshot = adapter.fetch_snapshot()
    except RegistryUnavailableError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        )
    return _to_capability_snapshot(reg_snapshot)


@router.get("", response_model=CapabilitySnapshot)
def list_capabilities(
    snapshot: Annotated[CapabilitySnapshot, Depends(get_authorized_snapshot)],
    query: str = "",
    owner: str | None = None,
    layer: str | None = None,
    status: str | None = None,
) -> CapabilitySnapshot:
    return search_capabilities(snapshot, query=query, owner=owner, layer=layer, status=status)

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.capability_discovery import CapabilitySnapshot, search_capabilities


router = APIRouter(prefix="/api/composer/capabilities", tags=["Composer"])


def get_authorized_snapshot() -> CapabilitySnapshot:
    """Provide a snapshot scoped to the caller once BIQOS and registry access are wired."""
    raise HTTPException(
        status_code=503,
        detail={
            "code": "capability_registry_unavailable",
            "message": "Authorized capability registry access is not configured.",
        },
    )


@router.get("", response_model=CapabilitySnapshot)
def list_capabilities(
    snapshot: Annotated[CapabilitySnapshot, Depends(get_authorized_snapshot)],
    query: str = "",
    owner: str | None = None,
    layer: str | None = None,
    status: str | None = None,
) -> CapabilitySnapshot:
    return search_capabilities(snapshot, query=query, owner=owner, layer=layer, status=status)

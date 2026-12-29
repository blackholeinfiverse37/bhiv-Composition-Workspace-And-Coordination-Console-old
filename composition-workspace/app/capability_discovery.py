from pydantic import BaseModel, ConfigDict, Field


class CapabilityDetails(BaseModel):
    """Optional discovery metadata supplied by the authorized source."""

    model_config = ConfigDict(frozen=True)

    inputs: tuple[str, ...] | None = None
    outputs: tuple[str, ...] | None = None
    dependencies: tuple[str, ...] | None = None
    authority_limits: tuple[str, ...] | None = None
    health: str | None = None


class CapabilitySummary(BaseModel):
    """Internal discovery fields populated by a registry adapter."""

    model_config = ConfigDict(frozen=True)

    capability_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    layer: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    status: str = Field(min_length=1)
    details: CapabilityDetails | None = None


class CapabilitySnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_id: str = Field(min_length=1)
    capabilities: tuple[CapabilitySummary, ...]


def search_capabilities(
    snapshot: CapabilitySnapshot,
    *,
    query: str = "",
    owner: str | None = None,
    layer: str | None = None,
    status: str | None = None,
) -> CapabilitySnapshot:
    terms = query.casefold().split()
    filters = {
        field: value.strip().casefold()
        for field, value in (("owner", owner), ("layer", layer), ("status", status))
        if value and value.strip()
    }
    matches = []
    for capability in snapshot.capabilities:
        if any(getattr(capability, field).casefold() != value for field, value in filters.items()):
            continue

        searchable_text = " ".join(
            (capability.capability_id, capability.name, capability.purpose)
        ).casefold()
        if all(term in searchable_text for term in terms):
            matches.append(capability)

    matches.sort(key=lambda capability: (capability.capability_id, capability.version))
    return CapabilitySnapshot(snapshot_id=snapshot.snapshot_id, capabilities=tuple(matches))

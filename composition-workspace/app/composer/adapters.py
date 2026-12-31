"""Live ecosystem adapters with fail-closed behavior when endpoints are unconfigured."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional, Protocol

import httpx

from app.composer.contracts import (
    CompositionConfig,
    IntegrationResult,
    RegistrySnapshot,
)


class RegistryUnavailableError(RuntimeError):
    """Raised when the live Capability Registry is unconfigured or unreachable."""

    def __init__(self, code: str, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class CapabilityRegistryPort(Protocol):
    """Port for fetching an authoritative RegistrySnapshot from Capability Registry."""

    def is_configured(self) -> bool: ...

    def fetch_snapshot(
        self,
        *,
        tenant_id: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> RegistrySnapshot: ...

    def status_report(self) -> IntegrationResult: ...


@dataclass
class HttpCapabilityRegistryAdapter:
    """HTTP adapter for the authoritative BHIV Capability Registry."""

    base_url: Optional[str] = None
    auth_token: Optional[str] = None
    timeout_seconds: float = 5.0
    transport: Optional[httpx.BaseTransport] = None

    @classmethod
    def from_env(cls) -> "HttpCapabilityRegistryAdapter":
        url = os.getenv("CAPABILITY_REGISTRY_URL", "").strip() or None
        token = os.getenv("CAPABILITY_REGISTRY_TOKEN", "").strip() or None
        timeout = float(os.getenv("CAPABILITY_REGISTRY_TIMEOUT_SECONDS", "5.0"))
        return cls(base_url=url, auth_token=token, timeout_seconds=timeout)

    def is_configured(self) -> bool:
        return bool(self.base_url)

    def status_report(self) -> IntegrationResult:
        if not self.base_url:
            return IntegrationResult(
                integration="Capability Registry",
                status="blocked",
                owner="Capability Registry / Agent Fabric Owners",
                missing_contract="CAPABILITY_REGISTRY_URL environment variable not configured",
                detail="Using local RegistrySnapshot ingestion until live Capability Registry URL is provided.",
            )
        return IntegrationResult(
            integration="Capability Registry",
            status="live",
            owner="Capability Registry / Agent Fabric Owners",
            detail=f"Configured against {self.base_url}",
        )

    def fetch_snapshot(
        self,
        *,
        tenant_id: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> RegistrySnapshot:
        if not self.base_url:
            raise RegistryUnavailableError(
                code="capability_registry_unavailable",
                message="Authorized capability registry access is not configured.",
                status_code=503,
            )

        endpoint = f"{self.base_url.rstrip('/')}/snapshots/latest"
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        if correlation_id:
            headers["X-Request-ID"] = correlation_id

        params: dict[str, str] = {}
        if tenant_id:
            params["tenant_id"] = tenant_id
        if jurisdiction:
            params["jurisdiction"] = jurisdiction

        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response = client.get(endpoint, headers=headers, params=params)
        except httpx.HTTPError as exc:
            raise RegistryUnavailableError(
                code="capability_registry_unreachable",
                message=f"Live Capability Registry request failed: {exc}",
                status_code=503,
            ) from exc

        if response.status_code >= 400:
            raise RegistryUnavailableError(
                code="capability_registry_error",
                message=f"Live Capability Registry returned HTTP {response.status_code}.",
                status_code=503,
            )

        try:
            return RegistrySnapshot.model_validate(response.json())
        except Exception as exc:
            raise RegistryUnavailableError(
                code="capability_registry_invalid_payload",
                message=f"Live Capability Registry returned invalid snapshot schema: {exc}",
                status_code=502,
            ) from exc


@dataclass
class HttpTantraHandoffAdapter:
    """HTTP adapter for handing off validated CompositionConfig to TANTRA."""

    handoff_url: Optional[str] = None
    auth_token: Optional[str] = None
    timeout_seconds: float = 5.0
    transport: Optional[httpx.BaseTransport] = None

    @classmethod
    def from_env(cls) -> "HttpTantraHandoffAdapter":
        url = os.getenv("TANTRA_HANDOFF_URL", "").strip() or None
        token = os.getenv("TANTRA_API_TOKEN", "").strip() or None
        timeout = float(os.getenv("TANTRA_TIMEOUT_SECONDS", "5.0"))
        return cls(handoff_url=url, auth_token=token, timeout_seconds=timeout)

    def status_report(self) -> IntegrationResult:
        if not self.handoff_url:
            return IntegrationResult(
                integration="TANTRA / Workflow Executor",
                status="blocked",
                owner="TANTRA / BIQOS Runtime Owners",
                missing_contract="TANTRA_HANDOFF_URL and TANTRA_API_TOKEN not configured",
                detail="Hand-off boundary validates configuration locally; live submission is blocked.",
            )
        return IntegrationResult(
            integration="TANTRA / Workflow Executor",
            status="live",
            owner="TANTRA / BIQOS Runtime Owners",
            detail=f"Configured against {self.handoff_url}",
        )

    def submit_config(
        self, config: CompositionConfig, correlation_id: str
    ) -> IntegrationResult:
        if not self.handoff_url:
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

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Request-ID": correlation_id,
        }
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"

        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response = client.post(
                    self.handoff_url,
                    headers=headers,
                    json=config.model_dump(mode="json"),
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="TANTRA / Workflow Executor",
                status="unavailable",
                owner="TANTRA / BIQOS Runtime Owners",
                missing_contract="Reachable TANTRA hand-off endpoint",
                detail=f"TANTRA hand-off request failed: {exc}",
            )

        if response.status_code >= 400:
            return IntegrationResult(
                integration="TANTRA / Workflow Executor",
                status="blocked",
                owner="TANTRA / BIQOS Runtime Owners",
                detail=f"TANTRA rejected hand-off with HTTP {response.status_code}.",
            )

        body = response.json() if response.content else {}
        ref_id = body.get("execution_reference") or body.get("reference_id")
        return IntegrationResult(
            integration="TANTRA / Workflow Executor",
            status="live",
            owner="TANTRA / BIQOS Runtime Owners",
            detail=f"Accepted by TANTRA (status={body.get('status', 'accepted')}).",
            reference_id=str(ref_id) if ref_id else None,
        )


@dataclass
class HttpBucketEvidenceAdapter:
    """HTTP adapter for persisting immutable composition evidence to Bucket."""

    bucket_url: Optional[str] = None
    auth_token: Optional[str] = None
    timeout_seconds: float = 5.0
    transport: Optional[httpx.BaseTransport] = None

    @classmethod
    def from_env(cls) -> "HttpBucketEvidenceAdapter":
        url = os.getenv("BUCKET_URL", "").strip() or None
        token = os.getenv("BUCKET_TOKEN", "").strip() or None
        return cls(bucket_url=url, auth_token=token)

    def persist_evidence(
        self, evidence_payload: dict[str, Any], correlation_id: str
    ) -> IntegrationResult:
        if not self.bucket_url:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="blocked",
                owner="Bucket / Replay Owners",
                missing_contract="BUCKET_URL environment variable not configured",
                detail="Lifecycle evidence reconstructed from local SQLite store; external Bucket write blocked.",
            )

        headers = {"Content-Type": "application/json", "X-Request-ID": correlation_id}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response = client.post(
                    f"{self.bucket_url.rstrip('/')}/evidence",
                    headers=headers,
                    json=evidence_payload,
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="unavailable",
                owner="Bucket / Replay Owners",
                detail=f"Bucket evidence request failed: {exc}",
            )

        if response.status_code >= 400:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="blocked",
                owner="Bucket / Replay Owners",
                detail=f"Bucket rejected evidence write with HTTP {response.status_code}.",
            )
        body = response.json() if response.content else {}
        return IntegrationResult(
            integration="Bucket + Replay",
            status="live",
            owner="Bucket / Replay Owners",
            detail="Evidence persisted to Bucket.",
            reference_id=str(body.get("evidence_id") or evidence_payload.get("evidence_id")),
        )


def build_ecosystem_matrix() -> list[IntegrationResult]:
    """Return honest status for all 9 Section 5 ecosystem integrations."""
    registry = HttpCapabilityRegistryAdapter.from_env().status_report()
    tantra = HttpTantraHandoffAdapter.from_env().status_report()

    biqos_mode = os.getenv("BIQOS_AUTH_MODE", "local").strip().lower()
    biqos = IntegrationResult(
        integration="BIQOS / CXO Suite",
        status="live" if biqos_mode in {"trusted_gateway", "hmac"} else "blocked",
        owner="Composer Team + BIQOS / CXO Owners",
        missing_contract=None
        if biqos_mode in {"trusted_gateway", "hmac"}
        else "BIQOS_AUTH_MODE=trusted_gateway|hmac and BIQOS staging shell/SSO not configured",
        detail=f"Auth mode is '{biqos_mode}'.",
    )

    agent_fabric_url = os.getenv("AGENT_FABRIC_URL", "").strip()
    agent_fabric = IntegrationResult(
        integration="Runtime Registry / Agent Fabric",
        status="live" if agent_fabric_url else "blocked",
        owner="Runtime Registry / Agent Fabric Owners",
        missing_contract=None if agent_fabric_url else "AGENT_FABRIC_URL not configured",
        detail=f"Configured against {agent_fabric_url}" if agent_fabric_url else "No live Agent Fabric endpoint configured.",
    )

    tms_url = os.getenv("TMS_GC_MDU_URL", "").strip()
    tms = IntegrationResult(
        integration="TMS / GC / MDU",
        status="live" if tms_url else "blocked",
        owner="TMS / GC / MDU Owners",
        missing_contract=None if tms_url else "TMS_GC_MDU_URL not configured",
        detail=f"Configured against {tms_url}" if tms_url else "Strategy, governance approval, and MDU endpoints not configured.",
    )

    bucket_url = os.getenv("BUCKET_URL", "").strip()
    bucket = IntegrationResult(
        integration="Bucket + Replay",
        status="live" if bucket_url else "blocked",
        owner="Bucket / Replay Owners",
        missing_contract=None if bucket_url else "BUCKET_URL not configured",
        detail="Local SQLite evidence/replay active; remote Bucket unconfigured." if not bucket_url else f"Configured against {bucket_url}",
    )

    insight_url = os.getenv("INSIGHTFLOW_URL", "").strip()
    insight = IntegrationResult(
        integration="InsightFlow",
        status="live" if insight_url else "blocked",
        owner="InsightFlow Owners",
        missing_contract=None if insight_url else "INSIGHTFLOW_URL not configured",
        detail="Local structured logs + /composer/metrics active; remote InsightFlow sink unconfigured." if not insight_url else f"Configured against {insight_url}",
    )

    kendra_url = os.getenv("NIYANTRAN_KENDRA_URL", "").strip()
    kendra = IntegrationResult(
        integration="Niyantran Kendra (Raj)",
        status="live" if kendra_url else "blocked",
        owner="Raj & Kendra Team",
        missing_contract=None if kendra_url else "NIYANTRAN_KENDRA_URL / control-centre placement not configured",
        detail="Read-only /composer/kendra/summary ready; Kendra UI linkage unconfigured." if not kendra_url else f"Configured against {kendra_url}",
    )

    pravah_url = os.getenv("PRAVAH_URL", "").strip()
    pravah = IntegrationResult(
        integration="Pravah (Rayyan / Alay)",
        status="live" if pravah_url else "blocked",
        owner="Rayyan / Alay & Pravah Team",
        missing_contract=None if pravah_url else "PRAVAH_URL not configured",
        detail="Read-only /composer/pravah/telemetry ready; live Pravah sink unconfigured." if not pravah_url else f"Configured against {pravah_url}",
    )

    return [
        biqos,
        registry,
        agent_fabric,
        tantra,
        tms,
        bucket,
        insight,
        kendra,
        pravah,
    ]

"""Live ecosystem adapters (Capability Registry) with fail-closed behavior."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional, Protocol

import httpx

from app.composer.contracts import IntegrationResult, RegistrySnapshot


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

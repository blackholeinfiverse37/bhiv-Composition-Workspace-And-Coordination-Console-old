"""Live ecosystem adapters with fail-closed behavior and real contract alignment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional, Protocol

import httpx

from app.composer.contracts import (
    AuthorityLimits,
    CapabilityManifest,
    CapabilityStatus,
    CompositionConfig,
    IntegrationResult,
    InterfaceContract,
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
    timeout_seconds: float = 3.0
    transport: Optional[httpx.BaseTransport] = None

    @classmethod
    def from_env(cls) -> "HttpTantraHandoffAdapter":
        url = os.getenv("TANTRA_HANDOFF_URL", "").strip() or None
        token = os.getenv("TANTRA_API_TOKEN", "").strip() or None
        timeout = float(os.getenv("TANTRA_TIMEOUT_SECONDS", "3.0"))
        return cls(handoff_url=url, auth_token=token, timeout_seconds=timeout)

    def _candidate_submit_url(self) -> str:
        assert self.handoff_url is not None
        base = self.handoff_url.rstrip("/")
        # Support either base host URL (e.g. http://163.128.209.18:3009) or full path
        if base.endswith(("/handoff", "/compose", "/execute")):
            return base
        return f"{base}/handoff"

    def probe(self) -> IntegrationResult:
        if not self.handoff_url:
            return IntegrationResult(
                integration="TANTRA / Workflow Executor",
                status="blocked",
                owner="TANTRA / BIQOS Runtime Owners",
                missing_contract="TANTRA_HANDOFF_URL and TANTRA_API_TOKEN not configured",
                detail="Hand-off boundary validates configuration locally; live submission is blocked.",
            )
        base = self.handoff_url.rstrip("/")
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                r = client.get(f"{base}/health")
                if r.status_code < 400:
                    return IntegrationResult(
                        integration="TANTRA / Workflow Executor",
                        status="live",
                        owner="TANTRA / BIQOS Runtime Owners",
                        detail=f"TANTRA reachable at {base} (HTTP {r.status_code}).",
                    )
                return IntegrationResult(
                    integration="TANTRA / Workflow Executor",
                    status="blocked",
                    owner="TANTRA / BIQOS Runtime Owners",
                    missing_contract=f"TANTRA health returned HTTP {r.status_code}",
                    detail=f"Endpoint {base}/health returned HTTP {r.status_code}.",
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="TANTRA / Workflow Executor",
                status="unavailable",
                owner="TANTRA / BIQOS Runtime Owners",
                missing_contract=f"Reachable TANTRA service at {base} and approved hand-off API contract",
                detail=f"Connection to TANTRA at {base} failed: {exc}",
            )

    def status_report(self) -> IntegrationResult:
        return self.probe()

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

        target_url = self._candidate_submit_url()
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
                    target_url,
                    headers=headers,
                    json=config.model_dump(mode="json"),
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="TANTRA / Workflow Executor",
                status="unavailable",
                owner="TANTRA / BIQOS Runtime Owners",
                missing_contract=f"Reachable TANTRA endpoint at {target_url}",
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
    """HTTP adapter aligned with BHIV Bucket (ArtifactEnvelope + /bucket/artifact + /bucket/validate-replay + /agents)."""

    bucket_url: Optional[str] = None
    auth_token: Optional[str] = None
    timeout_seconds: float = 5.0
    transport: Optional[httpx.BaseTransport] = None

    @classmethod
    def from_env(cls) -> "HttpBucketEvidenceAdapter":
        url = os.getenv("BUCKET_URL", "").strip() or None
        token = os.getenv("BUCKET_TOKEN", "").strip() or None
        timeout = float(os.getenv("BUCKET_TIMEOUT_SECONDS", "5.0"))
        return cls(bucket_url=url, auth_token=token, timeout_seconds=timeout)

    def _headers(self, correlation_id: Optional[str] = None) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        if correlation_id:
            headers["X-Request-ID"] = correlation_id
        return headers

    def probe(self) -> IntegrationResult:
        if not self.bucket_url:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="blocked",
                owner="Bucket / Replay Owners",
                missing_contract="BUCKET_URL not configured",
                detail="Local SQLite evidence/replay active; remote Bucket unconfigured.",
            )
        base = self.bucket_url.rstrip("/")
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                r = client.get(f"{base}/health", headers=self._headers())
                if r.status_code < 400:
                    data = r.json()
                    return IntegrationResult(
                        integration="Bucket + Replay",
                        status="live",
                        owner="Bucket / Replay Owners",
                        detail=(
                            f"Bucket live at {base} (version={data.get('bucket_version')}, "
                            f"artifacts={data.get('append_only_storage', {}).get('artifact_count')})."
                        ),
                    )
                return IntegrationResult(
                    integration="Bucket + Replay",
                    status="blocked",
                    owner="Bucket / Replay Owners",
                    detail=f"Bucket /health returned HTTP {r.status_code}.",
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="unavailable",
                owner="Bucket / Replay Owners",
                missing_contract=f"Reachable Bucket at {base}",
                detail=f"Bucket health check failed: {exc}",
            )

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

        base = self.bucket_url.rstrip("/")
        headers = self._headers(correlation_id)
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                latest_resp = client.get(f"{base}/bucket/latest-hash", headers=headers)
                if latest_resp.status_code >= 400:
                    return IntegrationResult(
                        integration="Bucket + Replay",
                        status="blocked",
                        owner="Bucket / Replay Owners",
                        detail=f"Bucket /bucket/latest-hash returned HTTP {latest_resp.status_code}.",
                    )
                latest_data = latest_resp.json()
                parent_hash = (
                    latest_data.get("last_hash")
                    or latest_data.get("latest_hash")
                    or latest_data.get("hash")
                )

                artifact_id = str(
                    evidence_payload.get("evidence_id") or f"evd-{correlation_id}"
                )
                envelope = {
                    "artifact_id": artifact_id,
                    "trace_id": correlation_id,
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "schema_version": "1.0.0",
                    "source_module_id": "bhiv-sovereign-agent-composer",
                    "artifact_type": "composition_evidence",
                    "parent_hash": parent_hash,
                    "payload": evidence_payload,
                }
                write_resp = client.post(
                    f"{base}/bucket/artifact",
                    headers=headers,
                    json=envelope,
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="unavailable",
                owner="Bucket / Replay Owners",
                detail=f"Bucket evidence request failed: {exc}",
            )

        if write_resp.status_code >= 400:
            return IntegrationResult(
                integration="Bucket + Replay",
                status="blocked",
                owner="Bucket / Replay Owners",
                detail=f"Bucket rejected artifact write with HTTP {write_resp.status_code}: {write_resp.text[:200]}",
            )
        body = write_resp.json() if write_resp.content else {}
        return IntegrationResult(
            integration="Bucket + Replay",
            status="live",
            owner="Bucket / Replay Owners",
            detail=f"Evidence artifact persisted to Bucket (hash={str(body.get('hash', ''))[:16]}...).",
            reference_id=str(body.get("artifact_id") or artifact_id),
        )

    def fetch_artifact(
        self, artifact_id: str, correlation_id: Optional[str] = None
    ) -> dict[str, Any]:
        if not self.bucket_url:
            raise RegistryUnavailableError(
                code="bucket_unavailable",
                message="BUCKET_URL is not configured.",
                status_code=503,
            )
        base = self.bucket_url.rstrip("/")
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                resp = client.get(
                    f"{base}/bucket/artifact/{artifact_id}",
                    headers=self._headers(correlation_id),
                )
        except httpx.HTTPError as exc:
            raise RegistryUnavailableError(
                code="bucket_unreachable",
                message=f"Bucket fetch failed: {exc}",
                status_code=503,
            ) from exc
        if resp.status_code >= 400:
            raise RegistryUnavailableError(
                code="bucket_artifact_not_found",
                message=f"Bucket returned HTTP {resp.status_code} for artifact '{artifact_id}'.",
                status_code=resp.status_code,
            )
        return resp.json()

    def validate_remote_replay(self, correlation_id: Optional[str] = None) -> dict[str, Any]:
        if not self.bucket_url:
            raise RegistryUnavailableError(
                code="bucket_unavailable",
                message="BUCKET_URL is not configured.",
                status_code=503,
            )
        base = self.bucket_url.rstrip("/")
        try:
            with httpx.Client(
                timeout=max(self.timeout_seconds, 10.0), transport=self.transport
            ) as client:
                resp = client.post(
                    f"{base}/bucket/validate-replay",
                    headers=self._headers(correlation_id),
                )
        except httpx.HTTPError as exc:
            raise RegistryUnavailableError(
                code="bucket_unreachable",
                message=f"Bucket validate-replay failed: {exc}",
                status_code=503,
            ) from exc
        if resp.status_code >= 400:
            raise RegistryUnavailableError(
                code="bucket_replay_error",
                message=f"Bucket /bucket/validate-replay returned HTTP {resp.status_code}.",
                status_code=502,
            )
        return resp.json()

    def fetch_agents_snapshot(
        self,
        *,
        snapshot_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> RegistrySnapshot:
        """Fetch live registered agents from Bucket GET /agents into a RegistrySnapshot."""
        if not self.bucket_url:
            raise RegistryUnavailableError(
                code="bucket_unavailable",
                message="BUCKET_URL is not configured.",
                status_code=503,
            )
        base = self.bucket_url.rstrip("/")
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                resp = client.get(
                    f"{base}/agents",
                    headers=self._headers(correlation_id),
                )
        except httpx.HTTPError as exc:
            raise RegistryUnavailableError(
                code="bucket_unreachable",
                message=f"Bucket /agents request failed: {exc}",
                status_code=503,
            ) from exc

        if resp.status_code >= 400:
            raise RegistryUnavailableError(
                code="bucket_agents_error",
                message=f"Bucket /agents returned HTTP {resp.status_code}.",
                status_code=503,
            )

        raw_agents = resp.json()
        manifests: list[CapabilityManifest] = []
        for agent in raw_agents:
            name = str(agent.get("name", "")).strip()
            if not name:
                continue
            domains = [str(d) for d in agent.get("domains", [])]
            caps_meta = agent.get("capabilities") or {}
            module_path = str(agent.get("module_path", "bhiv.agents"))
            manifests.append(
                CapabilityManifest(
                    capability_id=f"bhiv.agent.{name}",
                    name=name.replace("_", " ").title(),
                    owner="BHIV Bucket Agent Catalog",
                    layer=domains[0] if domains else "agent",
                    purpose=f"Live registered BHIV agent ({module_path}) covering domains: {', '.join(domains) or 'general'}.",
                    version="1.0.0",
                    status=CapabilityStatus.active,
                    interfaces=[
                        InterfaceContract(
                            name=f"{name}.input",
                            kind="schema",
                            version="1.0.0",
                        ),
                        InterfaceContract(
                            name=f"{name}.output",
                            kind="schema",
                            version="1.0.0",
                        ),
                    ],
                    runtime_constraints={
                        "chainable": bool(caps_meta.get("chainable", False)),
                        "memory_access": bool(caps_meta.get("memory_access", False)),
                        "module_path": module_path,
                    },
                    authority_limits=AuthorityLimits(
                        owned_actions=["execute_via_tantra_only"],
                        prohibited_actions=["direct_execution_inside_composer"],
                        required_permissions=[],
                    ),
                    tags=domains + ["bucket_registered"],
                    provenance_source=f"{base}/agents",
                )
            )

        snap_id = snapshot_id or f"snap-bucket-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
        return RegistrySnapshot(
            snapshot_id=snap_id,
            source=f"bucket_live:{base}/agents",
            capabilities=manifests,
        )


@dataclass
class HttpMduAdapter:
    """HTTP adapter for BHIV Intelligence Data Universe (MDU) Registry V1."""

    base_url: Optional[str] = None
    api_base_url: Optional[str] = None
    api_key: Optional[str] = None
    timeout_seconds: float = 5.0
    transport: Optional[httpx.BaseTransport] = None

    @classmethod
    def from_env(cls) -> "HttpMduAdapter":
        base = os.getenv("MDU_URL", "").strip() or None
        api_base = os.getenv("MDU_API_BASE_URL", "").strip() or (
            f"{base.rstrip('/')}/api/v1" if base else None
        )
        key = os.getenv("MDU_API_KEY", "").strip() or None
        timeout = float(os.getenv("MDU_TIMEOUT_SECONDS", "5.0"))
        return cls(
            base_url=base,
            api_base_url=api_base,
            api_key=key,
            timeout_seconds=timeout,
        )

    def _headers(self, correlation_id: Optional[str] = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        if correlation_id:
            headers["X-Request-ID"] = correlation_id
        return headers

    def probe(self) -> IntegrationResult:
        if not self.base_url and not self.api_base_url:
            return IntegrationResult(
                integration="TMS / GC / MDU",
                status="blocked",
                owner="TMS / GC / MDU Owners",
                missing_contract="MDU_URL / MDU_API_BASE_URL and MDU_API_KEY not configured",
                detail="Strategy, governance approval, and MDU endpoints not configured.",
            )

        health_base = (self.base_url or self.api_base_url or "").rstrip("/")
        if health_base.endswith("/api/v1"):
            health_base = health_base[: -len("/api/v1")]

        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                health_resp = client.get(f"{health_base}/health")
                if health_resp.status_code >= 400:
                    return IntegrationResult(
                        integration="TMS / GC / MDU",
                        status="blocked",
                        owner="MDU Owners",
                        detail=f"MDU /health returned HTTP {health_resp.status_code}.",
                    )
                health_data = health_resp.json()

                if not self.api_key:
                    return IntegrationResult(
                        integration="TMS / GC / MDU",
                        status="blocked",
                        owner="MDU Owners",
                        missing_contract="MDU_API_KEY (X-API-Key header) required for /api/v1/* endpoints",
                        detail=(
                            f"MDU /health reachable at {health_base} "
                            f"(version={health_data.get('version')}, checks={health_data.get('checks')}), "
                            "but MDU_API_KEY is not configured."
                        ),
                    )

                api_base = (self.api_base_url or f"{health_base}/api/v1").rstrip("/")
                summary_resp = client.get(
                    f"{api_base}/discovery/summary", headers=self._headers()
                )
                if summary_resp.status_code in (401, 403):
                    return IntegrationResult(
                        integration="TMS / GC / MDU",
                        status="blocked",
                        owner="MDU Owners",
                        missing_contract="Valid MDU_API_KEY with VIEWER+ role",
                        detail=f"MDU /discovery/summary returned HTTP {summary_resp.status_code}.",
                    )
                if summary_resp.status_code >= 400:
                    return IntegrationResult(
                        integration="TMS / GC / MDU",
                        status="blocked",
                        owner="MDU Owners",
                        detail=f"MDU /discovery/summary returned HTTP {summary_resp.status_code}.",
                    )
                return IntegrationResult(
                    integration="TMS / GC / MDU",
                    status="live",
                    owner="MDU Owners",
                    detail=f"MDU Registry live & authenticated at {api_base} (version={health_data.get('version')}).",
                )
        except httpx.HTTPError as exc:
            return IntegrationResult(
                integration="TMS / GC / MDU",
                status="unavailable",
                owner="MDU Owners",
                missing_contract=f"Reachable MDU at {health_base}",
                detail=f"MDU health/discovery check failed: {exc}",
            )

    def _get_json(self, path: str, *, correlation_id: Optional[str] = None, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        if not self.api_base_url:
            raise RegistryUnavailableError(
                code="mdu_unavailable",
                message="MDU_API_BASE_URL is not configured.",
                status_code=503,
            )
        if not self.api_key:
            raise RegistryUnavailableError(
                code="mdu_api_key_required",
                message="MDU_API_KEY (X-API-Key header) is required for /api/v1/* endpoints.",
                status_code=401,
            )
        url = f"{self.api_base_url.rstrip('/')}/{path.lstrip('/')}"
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                resp = client.get(
                    url, headers=self._headers(correlation_id), params=params
                )
        except httpx.HTTPError as exc:
            raise RegistryUnavailableError(
                code="mdu_unreachable",
                message=f"MDU request failed: {exc}",
                status_code=503,
            ) from exc

        if resp.status_code in (401, 403):
            raise RegistryUnavailableError(
                code="mdu_unauthorized",
                message=f"MDU rejected X-API-Key with HTTP {resp.status_code}.",
                status_code=resp.status_code,
            )
        if resp.status_code >= 400:
            raise RegistryUnavailableError(
                code="mdu_error",
                message=f"MDU returned HTTP {resp.status_code}: {resp.text[:200]}",
                status_code=502,
            )
        return resp.json()

    def get_discovery_summary(self, *, correlation_id: Optional[str] = None) -> dict[str, Any]:
        return self._get_json("/discovery/summary", correlation_id=correlation_id)

    def get_artifacts_summary(self, *, correlation_id: Optional[str] = None) -> dict[str, Any]:
        return self._get_json("/artifacts/summary", correlation_id=correlation_id)

    def validate_dataset_provenance(
        self, dataset_id: str, *, correlation_id: Optional[str] = None
    ) -> dict[str, Any]:
        return self._get_json(
            f"/discovery/provenance/validate/{dataset_id}",
            correlation_id=correlation_id,
        )

    def fetch_capability_artifacts_snapshot(
        self,
        *,
        snapshot_id: Optional[str] = None,
        artifact_type: str = "CAPABILITY",
        correlation_id: Optional[str] = None,
    ) -> RegistrySnapshot:
        """Fetch canonical artifacts from MDU /api/v1/artifacts/ into a RegistrySnapshot."""
        data = self._get_json(
            "/artifacts/",
            correlation_id=correlation_id,
            params={"artifact_type": artifact_type},
        )
        results = data.get("results", [])
        manifests: list[CapabilityManifest] = []
        status_map = {
            "ACTIVE": CapabilityStatus.active,
            "DEPRECATED": CapabilityStatus.deprecated,
            "ARCHIVED": CapabilityStatus.unavailable,
            "DRAFT": CapabilityStatus.unavailable,
        }
        for art in results:
            cid = str(art.get("canonical_id") or art.get("id") or "").strip()
            if not cid:
                continue
            raw_status = str(art.get("status", "ACTIVE")).upper()
            manifests.append(
                CapabilityManifest(
                    capability_id=cid,
                    name=str(art.get("artifact_name") or cid),
                    owner=str(art.get("owner_team") or art.get("owner_name") or "MDU"),
                    layer=str(art.get("artifact_type") or "CAPABILITY").lower(),
                    purpose=str(art.get("description") or f"MDU canonical {artifact_type} artifact"),
                    version=str(art.get("version") or "1.0.0"),
                    status=status_map.get(raw_status, CapabilityStatus.unavailable),
                    interfaces=[
                        InterfaceContract(
                            name=f"{cid}.contract",
                            kind="schema",
                            version=str(art.get("version") or "1.0.0"),
                        )
                    ],
                    tags=["mdu_canonical", str(art.get("artifact_type", "CAPABILITY")).lower()],
                    provenance_source=f"{self.api_base_url}/artifacts/{art.get('id', cid)}",
                )
            )
        snap_id = snapshot_id or f"snap-mdu-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
        return RegistrySnapshot(
            snapshot_id=snap_id,
            source=f"mdu_live:{self.api_base_url}/artifacts/",
            capabilities=manifests,
        )


def build_ecosystem_matrix(*, live_probe: bool = False) -> list[IntegrationResult]:
    """Return honest status for all 9 Section 5 ecosystem integrations."""
    registry = HttpCapabilityRegistryAdapter.from_env().status_report()
    tantra_adapter = HttpTantraHandoffAdapter.from_env()
    tantra = (
        tantra_adapter.probe()
        if live_probe or tantra_adapter.handoff_url
        else tantra_adapter.status_report()
    )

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

    mdu_adapter = HttpMduAdapter.from_env()
    tms = (
        mdu_adapter.probe()
        if (live_probe or mdu_adapter.base_url or mdu_adapter.api_base_url)
        else IntegrationResult(
            integration="TMS / GC / MDU",
            status="blocked",
            owner="TMS / GC / MDU Owners",
            missing_contract="MDU_URL / MDU_API_BASE_URL and MDU_API_KEY not configured",
            detail="Strategy, governance approval, and MDU endpoints not configured.",
        )
    )

    bucket_adapter = HttpBucketEvidenceAdapter.from_env()
    bucket = bucket_adapter.probe() if (live_probe or bucket_adapter.bucket_url) else IntegrationResult(
        integration="Bucket + Replay",
        status="blocked",
        owner="Bucket / Replay Owners",
        missing_contract="BUCKET_URL not configured",
        detail="Local SQLite evidence/replay active; remote Bucket unconfigured.",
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

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.database import get_session
from app.main import app


@pytest.fixture(name="session")
def session_fixture():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture(name="client")
def client_fixture(session: Session):
    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def _sample_snapshot(snapshot_id: str = "snap-2026-01", reversed_order: bool = False):
    caps = [
        {
            "capability_id": "cap.doc.writer",
            "name": "Document Writer",
            "owner": "MDU",
            "layer": "synthesis",
            "purpose": "Generate structured research reports from analysis",
            "version": "1.2.0",
            "status": "active",
            "interfaces": [{"name": "report.v1", "kind": "schema", "version": "1.2.0"}],
            "dependencies": [
                {
                    "capability_id": "cap.analysis.core",
                    "version_constraint": ">=1.0.0,<2.0.0",
                    "required_interface": "analysis.v1",
                    "required_interface_version": ">=1.0.0",
                }
            ],
            "authority_limits": {
                "required_permissions": ["compose:read", "doc:write"],
                "allowed_tenants": ["tenant-a", "default"],
                "allowed_jurisdictions": ["in", "global"],
            },
            "tags": ["reporting", "document"],
        },
        {
            "capability_id": "cap.analysis.core",
            "name": "Core Analyzer",
            "owner": "TMS",
            "layer": "reasoning",
            "purpose": "Analyze retrieved evidence chunks",
            "version": "1.1.0",
            "status": "active",
            "interfaces": [{"name": "analysis.v1", "kind": "api", "version": "1.1.0"}],
            "dependencies": [
                {
                    "capability_id": "cap.retrieval.vector",
                    "version_constraint": ">=1.0.0",
                }
            ],
            "authority_limits": {
                "required_permissions": ["compose:read"],
                "allowed_tenants": ["tenant-a", "default"],
                "allowed_jurisdictions": ["in", "global"],
            },
            "tags": ["analysis"],
        },
        {
            "capability_id": "cap.retrieval.vector",
            "name": "Vector Retriever",
            "owner": "Bucket",
            "layer": "retrieval",
            "purpose": "Retrieve indexed documents",
            "version": "1.0.0",
            "status": "active",
            "interfaces": [{"name": "retrieval.v1", "kind": "api", "version": "1.0.0"}],
            "dependencies": [],
            "authority_limits": {
                "required_permissions": ["compose:read"],
                "allowed_tenants": ["tenant-a", "default"],
                "allowed_jurisdictions": ["in", "global"],
            },
            "tags": ["retrieval"],
        },
    ]
    if reversed_order:
        caps = list(reversed(caps))
    return {"snapshot_id": snapshot_id, "source": "authoritative_registry", "capabilities": caps}


# ---------- Identity, Health & Discovery ----------
def test_identity_and_health(client):
    ident = client.get("/composer/identity")
    assert ident.status_code == 200
    data = ident.json()
    assert data["service_id"] == "bhiv-sovereign-agent-composer"
    assert data["role"] == "pre_execution_composition_layer"
    assert "workflow_execution" in data["authority_not_owned"]

    health = client.get("/composer/health")
    assert health.status_code == 200
    assert health.json()["core_engine"] == "operational"
    assert health.json()["ecosystem_integrations"]["TANTRA / Workflow Executor"].startswith("blocked")

    ready = client.get("/composer/ready")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True


def test_snapshot_ingest_and_discovery(client):
    res = client.post("/composer/snapshots", json=_sample_snapshot())
    assert res.status_code == 201
    assert res.json()["manifest_count"] == 3

    # Re-ingesting with same ID but different content must fail with 409
    mutated = _sample_snapshot()
    mutated["capabilities"].pop()
    conflict = client.post("/composer/snapshots", json=mutated)
    assert conflict.status_code == 409

    # Discovery search & filter
    found = client.get("/composer/capabilities", params={"snapshot_id": "snap-2026-01", "layer": "retrieval"})
    assert found.status_code == 200
    assert len(found.json()) == 1
    assert found.json()[0]["capability_id"] == "cap.retrieval.vector"

    detail = client.get("/composer/capabilities/cap.doc.writer", params={"snapshot_id": "snap-2026-01"})
    assert detail.status_code == 200
    assert detail.json()["version"] == "1.2.0"


# ---------- Determinism & Transitive Resolution ----------
def test_deterministic_composition_and_transitive_order(client):
    client.post("/composer/snapshots", json=_sample_snapshot("snap-1", reversed_order=False))
    client.post("/composer/snapshots", json=_sample_snapshot("snap-2", reversed_order=True))

    payload_base = {
        "objective": {
            "objective_id": "obj-rep",
            "title": "Research Reporting Assistant",
            "description": "Generate research reports",
            "required_tags": ["reporting"],
        },
        "policy_context": {
            "tenant_id": "tenant-a",
            "jurisdiction": "in",
            "granted_permissions": ["compose:read", "doc:write"],
        },
    }

    r1 = client.post("/composer/compose", json={"snapshot_id": "snap-1", **payload_base}).json()
    r2 = client.post("/composer/compose", json={"snapshot_id": "snap-1", **payload_base}).json()
    r3 = client.post("/composer/compose", json={"snapshot_id": "snap-2", **payload_base}).json()

    assert r1["is_valid"] is True
    assert r1["handoff_boundary"]["composer_executes"] is False
    assert r1["graph"]["execution_order"] == [
        "cap.retrieval.vector",
        "cap.analysis.core",
        "cap.doc.writer",
    ]
    # Identical inputs -> identical hashes regardless of input manifest order
    assert r1["config_hash"] == r2["config_hash"]
    assert r1["graph"]["graph_hash"] == r3["graph"]["graph_hash"]


# ---------- Negative Tests ----------
def test_negative_missing_dependency(client):
    snap = _sample_snapshot("snap-missing")
    snap["capabilities"] = [c for c in snap["capabilities"] if c["capability_id"] != "cap.retrieval.vector"]
    client.post("/composer/snapshots", json=snap)

    res = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-missing",
            "objective": {"title": "Report", "required_capabilities": ["cap.doc.writer"]},
            "policy_context": {"tenant_id": "tenant-a", "jurisdiction": "in", "granted_permissions": ["compose:read", "doc:write"]},
        },
    ).json()

    assert res["is_valid"] is False
    assert any(d["code"] == "MISSING_DEPENDENCY" for d in res["diagnostics"])
    assert res["handoff_boundary"]["ready_for_handoff"] is False


def test_negative_cyclic_dependency(client):
    snap = {
        "snapshot_id": "snap-cycle",
        "capabilities": [
            {
                "capability_id": "cap.a",
                "name": "A",
                "owner": "X",
                "layer": "core",
                "purpose": "A",
                "version": "1.0.0",
                "dependencies": [{"capability_id": "cap.b", "version_constraint": ">=1.0.0"}],
            },
            {
                "capability_id": "cap.b",
                "name": "B",
                "owner": "X",
                "layer": "core",
                "purpose": "B",
                "version": "1.0.0",
                "dependencies": [{"capability_id": "cap.a", "version_constraint": ">=1.0.0"}],
            },
        ],
    }
    client.post("/composer/snapshots", json=snap)
    res = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-cycle",
            "objective": {"title": "Cycle", "required_capabilities": ["cap.a"]},
        },
    ).json()

    assert res["is_valid"] is False
    assert any(d["code"] == "CYCLIC_DEPENDENCY" for d in res["diagnostics"])
    assert res["graph"]["execution_order"] == []


def test_negative_version_and_schema_incompatibility(client):
    snap = _sample_snapshot("snap-incompat")
    # Downgrade analysis.v1 interface version to 0.5.0 so >=1.0.0 fails
    snap["capabilities"][1]["interfaces"][0]["version"] = "0.5.0"
    client.post("/composer/snapshots", json=snap)

    res = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-incompat",
            "objective": {"title": "Report", "required_capabilities": ["cap.doc.writer"]},
            "policy_context": {"tenant_id": "tenant-a", "jurisdiction": "in", "granted_permissions": ["compose:read", "doc:write"]},
        },
    ).json()

    assert res["is_valid"] is False
    assert any(d["code"] == "SCHEMA_INCOMPATIBLE" for d in res["diagnostics"])


def test_negative_permission_and_tenant_boundary(client):
    client.post("/composer/snapshots", json=_sample_snapshot("snap-sec"))
    res = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-sec",
            "objective": {"title": "Report", "required_capabilities": ["cap.doc.writer"]},
            "policy_context": {
                "tenant_id": "unauthorized-tenant",
                "jurisdiction": "eu",
                "granted_permissions": [],
            },
        },
    ).json()

    codes = {d["code"] for d in res["diagnostics"]}
    assert res["is_valid"] is False
    assert "TENANT_BOUNDARY_VIOLATION" in codes
    assert "PERMISSION_DENIED" in codes


def test_negative_conflicting_capabilities(client):
    snap = _sample_snapshot("snap-conflict")
    snap["capabilities"][0]["conflicts_with"] = ["cap.retrieval.vector"]
    client.post("/composer/snapshots", json=snap)

    res = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-conflict",
            "objective": {"title": "Report", "required_capabilities": ["cap.doc.writer"]},
            "policy_context": {"tenant_id": "tenant-a", "jurisdiction": "in", "granted_permissions": ["compose:read", "doc:write"]},
        },
    ).json()

    assert res["is_valid"] is False
    assert any(d["code"] == "CONFLICTING_CAPABILITY" for d in res["diagnostics"])


# ---------- Save, Version, Reproduce, Compare, Export, Handoff ----------
def test_save_version_reproduce_compare_export_and_handoff(client):
    client.post("/composer/snapshots", json=_sample_snapshot("snap-v1"))

    # Save v1
    v1 = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-v1",
            "composition_id": "comp-research",
            "save": True,
            "actor": "rhugved",
            "objective": {
                "objective_id": "obj-1",
                "title": "Research Assistant",
                "required_capabilities": ["cap.retrieval.vector"],
            },
            "policy_context": {
                "tenant_id": "tenant-a",
                "jurisdiction": "in",
                "granted_permissions": ["compose:read", "doc:write"],
            },
        },
    ).json()
    assert v1["version"] == 1
    assert v1["is_valid"] is True

    # Create v2 adding cap.doc.writer
    v2 = client.post(
        "/composer/compositions/comp-research/revisions",
        json={
            "snapshot_id": "snap-v1",
            "actor": "rhugved",
            "objective": {
                "objective_id": "obj-1",
                "title": "Research Assistant",
                "required_capabilities": ["cap.doc.writer"],
            },
        },
    ).json()
    assert v2["version"] == 2
    assert v2["is_valid"] is True

    # Reproduce v2
    rep = client.post("/composer/compositions/comp-research/reproduce?version=2").json()
    assert rep["deterministic_match"] is True
    assert rep["stored_config_hash"] == rep["reproduced_config_hash"]

    # Compare v1 vs v2
    diff = client.get("/composer/compositions/comp-research/compare?v1=1&v2=2").json()
    assert "cap.doc.writer" in diff["added_capabilities"]
    assert "cap.analysis.core" in diff["added_capabilities"]
    assert diff["graph_hash_changed"] is True

    # Export readable summary
    summary = client.get("/composer/compositions/comp-research/export?format=summary")
    assert summary.status_code == 200
    assert "comp-research v2" in summary.text
    assert "Composer does NOT execute" in summary.text

    # Handoff returns explicit blocked status (not fake success)
    handoff = client.post("/composer/compositions/comp-research/handoff").json()
    assert handoff["status"] == "blocked"
    assert handoff["integration"] == "TANTRA / Workflow Executor"


def test_live_registry_sync_blocked_when_unconfigured(client, monkeypatch):
    monkeypatch.delenv("CAPABILITY_REGISTRY_URL", raising=False)
    res = client.post("/composer/snapshots/sync")
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "capability_registry_unavailable"


def test_live_registry_adapter_and_sync_with_mock_http(client, monkeypatch):
    import httpx
    from app.composer.adapters import HttpCapabilityRegistryAdapter

    snap = _sample_snapshot("snap-live-01")
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=snap)
    )

    monkeypatch.setattr(
        HttpCapabilityRegistryAdapter,
        "from_env",
        classmethod(
            lambda cls: cls(
                base_url="https://registry.bhiv.local",
                auth_token="test-token",
                transport=transport,
            )
        ),
    )

    health = client.get("/composer/health").json()
    assert health["ecosystem_integrations"]["Capability Registry"] == "live_configured"

    synced = client.post("/composer/snapshots/sync")
    assert synced.status_code == 201
    assert synced.json()["snapshot_id"] == "snap-live-01"
    assert synced.json()["manifest_count"] == 3

    discovered = client.get("/api/composer/capabilities?query=writer")
    assert discovered.status_code == 200
    data = discovered.json()
    assert data["snapshot_id"] == "snap-live-01"
    assert len(data["capabilities"]) == 1
    assert data["capabilities"][0]["capability_id"] == "cap.doc.writer"


def test_biqos_hmac_auth_and_tenant_enforcement(client, monkeypatch):
    import hashlib
    import hmac

    client.post("/composer/snapshots", json=_sample_snapshot("snap-hmac"))
    monkeypatch.setenv("BIQOS_AUTH_MODE", "hmac")
    monkeypatch.setenv("BIQOS_SHARED_SECRET", "super-secret-signing-key")

    payload = {
        "snapshot_id": "snap-hmac",
        "objective": {"title": "Report", "required_capabilities": ["cap.doc.writer"]},
    }

    # Missing signature -> 403
    bad = client.post(
        "/composer/compose",
        json=payload,
        headers={
            "X-BIQOS-Actor": "rhugved",
            "X-BIQOS-Tenant": "tenant-a",
            "X-BIQOS-Jurisdiction": "in",
            "X-BIQOS-Permissions": "compose:read,doc:write",
        },
    )
    assert bad.status_code == 403
    assert bad.json()["detail"]["code"] == "BIQOS_SIGNATURE_INVALID"

    # Valid signature
    canonical = "rhugved:tenant-a:in:compose:read,doc:write"
    sig = hmac.new(
        b"super-secret-signing-key", canonical.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    headers = {
        "X-BIQOS-Actor": "rhugved",
        "X-BIQOS-Tenant": "tenant-a",
        "X-BIQOS-Jurisdiction": "in",
        "X-BIQOS-Permissions": "compose:read,doc:write",
        "X-BIQOS-Signature": sig,
    }

    # Cross-tenant mismatch -> 403
    cross = client.post(
        "/composer/compose",
        json={**payload, "policy_context": {"tenant_id": "tenant-b"}},
        headers=headers,
    )
    assert cross.status_code == 403
    assert cross.json()["detail"]["code"] == "TENANT_BOUNDARY_VIOLATION"

    # Authorized request derives permissions & actor from BIQOS headers
    ok = client.post("/composer/compose", json=payload, headers=headers)
    assert ok.status_code == 200
    body = ok.json()
    assert body["is_valid"] is True
    assert body["provenance"]["actor"] == "rhugved"
    assert body["provenance"]["auth_source"] == "biqos_hmac"


def test_secret_redaction():
    from app.composer.security import redact_secrets

    raw = {
        "actor": "rhugved",
        "api_key": "sk-12345",
        "nested": {"auth_token": "tok-xyz", "safe": "ok"},
    }
    redacted = redact_secrets(raw)
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["auth_token"] == "[REDACTED]"
    assert redacted["nested"]["safe"] == "ok"


def test_evidence_replay_kendra_pravah_metrics_and_integrations(client):
    client.post("/composer/snapshots", json=_sample_snapshot("snap-evd"))
    saved = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-evd",
            "composition_id": "comp-evd",
            "save": True,
            "actor": "rhugved",
            "objective": {"title": "Evidence Demo", "required_capabilities": ["cap.doc.writer"]},
            "policy_context": {
                "tenant_id": "tenant-a",
                "jurisdiction": "in",
                "granted_permissions": ["compose:read", "doc:write"],
            },
        },
    )
    assert saved.status_code == 200

    evd = client.get("/composer/compositions/comp-evd/evidence")
    assert evd.status_code == 200
    evd_data = evd.json()
    assert evd_data["evidence_id"].startswith("evd-")
    assert evd_data["hash_verification"]["integrity_verified"] is True
    assert evd_data["bucket_persistence"]["status"] == "blocked"
    assert len(evd_data["lifecycle_steps"]) == 6

    replay = client.post("/composer/compositions/comp-evd/replay")
    assert replay.status_code == 200
    assert replay.json()["hash_verification"]["integrity_verified"] is True

    kendra = client.get("/composer/kendra/summary")
    assert kendra.status_code == 200
    assert kendra.json()["total_compositions"] >= 1

    pravah = client.get("/composer/pravah/telemetry")
    assert pravah.status_code == 200
    assert pravah.json()["metrics"]["compositions_total"] >= 1

    metrics = client.get("/composer/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["revisions_saved"] >= 1

    matrix = client.get("/composer/integrations")
    assert matrix.status_code == 200
    assert len(matrix.json()) == 9


def test_live_tantra_handoff_adapter_with_mock_http(client, monkeypatch):
    import httpx
    from app.composer.adapters import HttpTantraHandoffAdapter

    client.post("/composer/snapshots", json=_sample_snapshot("snap-tantra"))
    client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-tantra",
            "composition_id": "comp-tantra",
            "save": True,
            "objective": {"title": "Tantra Test", "required_capabilities": ["cap.doc.writer"]},
            "policy_context": {
                "tenant_id": "tenant-a",
                "jurisdiction": "in",
                "granted_permissions": ["compose:read", "doc:write"],
            },
        },
    )

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            202, json={"status": "accepted", "execution_reference": "tantra-exec-42"}
        )
    )
    monkeypatch.setattr(
        HttpTantraHandoffAdapter,
        "from_env",
        classmethod(
            lambda cls: cls(
                handoff_url="https://tantra.bhiv.local/handoff",
                auth_token="tantra-tok",
                transport=transport,
            )
        ),
    )

    res = client.post("/composer/compositions/comp-tantra/handoff")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "live"
    assert data["reference_id"] == "tantra-exec-42"


def test_bucket_agents_sync_evidence_and_replay_with_mock_http(client, monkeypatch):
    import httpx
    from app.composer.adapters import HttpBucketEvidenceAdapter

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/health":
            return httpx.Response(200, json={"status": "healthy", "bucket_version": "1.0.0", "append_only_storage": {"artifact_count": 10}})
        if path == "/agents":
            return httpx.Response(200, json=[
                {"name": "cashflow_analyzer", "domains": ["finance"], "module_path": "agents.cashflow_analyzer", "capabilities": {"chainable": True, "memory_access": True}},
            ])
        if path == "/bucket/latest-hash":
            return httpx.Response(200, json={"last_hash": "abc123", "artifact_count": 10})
        if path == "/bucket/artifact":
            body = request.read()
            assert b"bhiv-sovereign-agent-composer" in body
            return httpx.Response(200, json={"status": "stored", "artifact_id": "evd-mock-1", "hash": "def456"})
        if path == "/bucket/validate-replay":
            return httpx.Response(200, json={"valid": True, "artifact_count": 11, "last_hash": "def456"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        HttpBucketEvidenceAdapter,
        "from_env",
        classmethod(
            lambda cls: cls(bucket_url="http://bucket.bhiv.local:8012", transport=transport)
        ),
    )

    synced = client.post("/composer/snapshots/sync-bucket?snapshot_id=snap-bucket-test")
    assert synced.status_code == 201
    assert synced.json()["manifest_count"] == 1

    client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-bucket-test",
            "composition_id": "comp-bucket-test",
            "save": True,
            "objective": {"title": "Finance", "required_capabilities": ["bhiv.agent.cashflow_analyzer"]},
        },
    )

    evd = client.get("/composer/compositions/comp-bucket-test/evidence")
    assert evd.status_code == 200
    assert evd.json()["bucket_persistence"]["status"] == "live"
    assert evd.json()["bucket_persistence"]["reference_id"] == "evd-mock-1"

    replay = client.post("/composer/compositions/comp-bucket-test/replay")
    assert replay.status_code == 200
    assert replay.json()["bucket_replay_validation"]["valid"] is True


def test_mdu_adapter_fail_closed_and_authenticated_sync(client, monkeypatch):
    import httpx
    from app.composer.adapters import HttpMduAdapter

    # Without key -> 401 fail closed
    monkeypatch.setenv("MDU_URL", "https://parakosha.blackholeinfiverse.com")
    monkeypatch.setenv("MDU_API_BASE_URL", "https://parakosha.blackholeinfiverse.com/api/v1")
    monkeypatch.delenv("MDU_API_KEY", raising=False)
    unauth = client.get("/composer/mdu/summary")
    assert unauth.status_code == 401
    assert unauth.json()["detail"]["code"] == "mdu_api_key_required"

    # With valid X-API-Key -> live summary + canonical CAPABILITY sync
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "healthy", "version": "1.0.0"})
        assert request.headers.get("X-API-Key") == "mdu-viewer-key"
        if request.url.path == "/api/v1/discovery/summary":
            return httpx.Response(200, json={"total_datasets": 12, "trusted": 9})
        if request.url.path == "/api/v1/artifacts/summary":
            return httpx.Response(200, json={"total_artifacts": 4})
        if request.url.path == "/api/v1/artifacts/":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "artifact_type": "CAPABILITY",
                    "results": [
                        {
                            "id": "art-1",
                            "canonical_id": "BHIV-ART-CAP-SEARCH-001",
                            "artifact_type": "CAPABILITY",
                            "artifact_name": "Canonical Search Capability",
                            "description": "MDU registered capability",
                            "version": "1.0.0",
                            "status": "ACTIVE",
                            "owner_name": "MDU Owner",
                            "owner_team": "MDU",
                        }
                    ],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        HttpMduAdapter,
        "from_env",
        classmethod(
            lambda cls: cls(
                base_url="https://parakosha.blackholeinfiverse.com",
                api_base_url="https://parakosha.blackholeinfiverse.com/api/v1",
                api_key="mdu-viewer-key",
                transport=transport,
            )
        ),
    )

    summary = client.get("/composer/mdu/summary")
    assert summary.status_code == 200
    assert summary.json()["discovery_summary"]["trusted"] == 9

    synced = client.post("/composer/snapshots/sync-mdu?snapshot_id=snap-mdu-test")
    assert synced.status_code == 201
    assert synced.json()["manifest_count"] == 1

    composed = client.post(
        "/composer/compose",
        json={
            "snapshot_id": "snap-mdu-test",
            "objective": {
                "title": "MDU Capability",
                "required_capabilities": ["BHIV-ART-CAP-SEARCH-001"],
            },
        },
    )
    assert composed.status_code == 200
    assert composed.json()["is_valid"] is True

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

import pytest
from fastapi.testclient import TestClient

from app.capability_discovery import CapabilityDetails, CapabilitySnapshot, CapabilitySummary, search_capabilities
from app.main import app
from app.routers.capabilities import get_authorized_snapshot


@pytest.fixture
def snapshot():
    retrieval = CapabilitySummary(
        capability_id="retrieval",
        name="Document Search",
        version="1.0",
        owner="Research Team",
        layer="retrieval",
        purpose="Find approved reports",
        status="active",
    )
    older_version = retrieval.model_copy(update={"version": "0.9", "status": "deprecated"})
    analysis = CapabilitySummary(
        capability_id="analysis",
        name="Report Analysis",
        version="2.0",
        owner="Analysis Team",
        layer="analysis",
        purpose="Summarize approved reports",
        status="active",
    )
    return CapabilitySnapshot(
        snapshot_id="test-registry-revision",
        capabilities=(retrieval, older_version, analysis),
    )


def test_search_combines_query_and_filters(snapshot):
    result = search_capabilities(
        snapshot,
        query=" DOCUMENT reports ",
        owner="research team",
        layer="retrieval",
        status="ACTIVE",
    )

    assert result.snapshot_id == snapshot.snapshot_id
    assert result.capabilities == (snapshot.capabilities[0],)


def test_discovery_order_is_independent_of_registry_order(snapshot):
    reversed_snapshot = snapshot.model_copy(
        update={"capabilities": tuple(reversed(snapshot.capabilities))}
    )

    result = search_capabilities(snapshot)

    assert result == search_capabilities(reversed_snapshot)
    assert [(item.capability_id, item.version) for item in result.capabilities] == [
        ("analysis", "2.0"),
        ("retrieval", "0.9"),
        ("retrieval", "1.0"),
    ]


def test_no_matching_capabilities_preserves_registry_revision(snapshot):
    result = search_capabilities(snapshot, query="unlisted")

    assert result.snapshot_id == snapshot.snapshot_id
    assert result.capabilities == ()
    assert len(snapshot.capabilities) == 3


def test_discovery_api_reports_unconfigured_access():
    response = TestClient(app).get("/api/composer/capabilities")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "capability_registry_unavailable"


def test_discovery_api_filters_authorized_snapshot(snapshot, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_authorized_snapshot, lambda: snapshot)

    response = TestClient(app).get(
        "/api/composer/capabilities",
        params={"query": "document", "status": "active"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "snapshot_id": snapshot.snapshot_id,
        "capabilities": [snapshot.capabilities[0].model_dump()],
    }


def test_discovery_preserves_registry_details_and_missing_fields(snapshot, monkeypatch):
    details = CapabilityDetails(
        inputs=("Document query v1",),
        outputs=("Search results v2",),
        dependencies=(),
        authority_limits=("Read approved records only",),
    )
    capability = snapshot.capabilities[0].model_copy(update={"details": details})
    authorized = snapshot.model_copy(update={"capabilities": (capability, snapshot.capabilities[2])})
    monkeypatch.setitem(app.dependency_overrides, get_authorized_snapshot, lambda: authorized)

    response = TestClient(app).get("/api/composer/capabilities")

    assert response.status_code == 200
    analysis, retrieval = response.json()["capabilities"]
    assert analysis["details"] is None
    assert retrieval["details"] == {
        "inputs": ["Document query v1"],
        "outputs": ["Search results v2"],
        "dependencies": [],
        "authority_limits": ["Read approved records only"],
        "health": None,
    }

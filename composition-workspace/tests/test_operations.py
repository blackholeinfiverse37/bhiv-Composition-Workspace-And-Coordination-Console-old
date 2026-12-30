import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, create_engine

from app.database import get_session
from app.main import app


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://")

    def get_test_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, get_test_session)
    monkeypatch.setattr("app.main.init_db", lambda: None)
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def test_health_and_readiness_with_database(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}


def test_database_failure_is_reported_without_internal_details(client, monkeypatch):
    class UnavailableSession:
        def execute(self, statement):
            raise OperationalError(str(statement), {}, RuntimeError("internal connection error"))

    monkeypatch.setitem(app.dependency_overrides, get_session, UnavailableSession)
    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {
        "detail": {
            "code": "database_unavailable",
            "message": "Workspace database is unavailable.",
        }
    }
    assert client.get("/healthz").status_code == 200


def test_discovery_failure_has_correlated_log_without_query(client, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    response = client.get("/api/composer/capabilities", params={"query": "private-search"})
    second = client.get("/healthz")

    request_id = response.headers["x-request-id"]
    logs = [json.loads(record.message) for record in caplog.records if record.name == "uvicorn.error"]
    log = next(record for record in logs if record["request_id"] == request_id)
    assert response.status_code == log["status_code"] == 503
    assert log["route"] == "/api/composer/capabilities"
    assert log["method"] == "GET"
    assert log["duration_ms"] >= 0
    assert second.headers["x-request-id"] != request_id
    assert "private-search" not in caplog.text

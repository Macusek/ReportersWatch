import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from reporterswatch_api.config import Settings
from reporterswatch_api.database import check_database
from reporterswatch_api.main import app, create_app
from reporterswatch_api.models import JobStatus, Role


@pytest.mark.parametrize("available", [True, False])
def test_health_and_readiness(available):
    with TestClient(create_app(database_check=lambda: available)) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {
            "api": "ok",
            "status": "ok" if available else "degraded",
            "db": "ok" if available else "unavailable",
        }
        assert client.get("/ready").status_code == (200 if available else 503)


def test_demo_exposes_no_mutations_or_media():
    with TestClient(create_app(database_check=lambda: True)) as client:
        assert client.get("/jobs").json() == {"items": [], "total": 0}
        assert client.post("/jobs", json={}).status_code == 405
        assert client.get("/jobs/original").status_code == 404
        assert client.post("/login", json={}).status_code == 404
        assert client.get("/contract").json()["statuses"] == list(JobStatus)


def test_versioned_contract_matches():
    root = Path(__file__).resolve().parents[2]
    assert json.loads((root / "contracts/openapi.json").read_text("utf-8")) == app.openapi()
    assert json.loads((root / "contracts/statuses.json").read_text("utf-8")) == {
        "statuses": list(JobStatus),
        "roles": list(Role),
    }


@pytest.mark.parametrize("seconds", [4, 604801])
def test_retention_rejects_outside_range(seconds):
    with pytest.raises(ValidationError):
        Settings(retention_seconds=seconds)


@pytest.mark.parametrize("seconds", [5, 604800])
def test_retention_accepts_boundaries(seconds):
    assert Settings(retention_seconds=seconds).retention_seconds == seconds


@pytest.mark.parametrize(
    "settings",
    [
        {"env": "test", "enable_dev_accounts": True},
        {"env": "production"},
        {"database_url": "sqlite:///x"},
        {"database_url": "not a database"},
        {"redis_url": "http://example.invalid"},
    ],
)
def test_unsafe_configuration_rejected(settings):
    with pytest.raises(ValidationError):
        Settings(**settings)


def test_database_probe_executes_query_and_handles_driver_failure():
    engine = create_engine("sqlite://")
    assert check_database(engine)
    engine.dispose()

    class FailedEngine:
        def connect(self):
            raise OperationalError("hidden", {}, Exception("secret"))

    assert not check_database(FailedEngine())

import importlib.util
import json
import logging
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from openapi_spec_validator import validate
import yaml

from internal.config.settings import Settings
from internal.controller.errors import install_error_handlers
from internal.controller.health import create_health_router
from internal.controller.middleware import RequestLogFormatter
from internal.domain.models import Actor
from internal.service.health import HealthService


def test_readiness_checks_database_for_each_request():
    database = Mock()
    database.is_available.side_effect = [True, False, True]
    service = HealthService("Test", "1", "test", database)
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(create_health_router(service))
    with TestClient(app) as client:
        for expected_status, expected_state in [(200, "UP"), (503, "DOWN"), (200, "UP")]:
            response = client.get("/api/v1/health")
            assert response.status_code == expected_status
            assert response.json()["status"] == response.json()["db"] == expected_state
            UUID(response.headers["X-Request-ID"])
    assert database.is_available.call_count == 3


def test_access_log_is_json_with_duration_identity_and_no_secrets(caplog):
    app = FastAPI()
    install_error_handlers(app)
    user_id = uuid4()

    @app.post("/probe/{item_id}")
    def probe(item_id: str, request: Request):
        request.state.actor = Actor(user_id, "user")
        return {"ok": True}

    with TestClient(app) as client, caplog.at_level(logging.INFO):
        response = client.post(
            "/probe/private-value?password=secret-query",
            json={"password": "secret-body"},
            headers={"Authorization": "Bearer secret-token"},
        )
    records = [record for record in caplog.records if hasattr(record, "access_event")]
    assert len(records) == 1
    text = RequestLogFormatter().format(records[0])
    log = json.loads(text)
    assert log["requestId"] == response.headers["X-Request-ID"]
    assert log["method"] == "POST" and log["path"] == "/probe/{item_id}"
    assert log["status"] == 200 and log["durationMs"] >= 0
    assert log["userId"] == str(user_id)
    for secret in ("secret-query", "secret-body", "secret-token", "private-value", "Authorization"):
        assert secret not in text


def test_unknown_paths_cannot_inject_secrets_into_access_log(caplog):
    app = FastAPI()
    install_error_handlers(app)
    with TestClient(app) as client, caplog.at_level(logging.INFO):
        assert client.get("/unknown/secret-token").status_code == 404
    records = [record for record in caplog.records if hasattr(record, "access_event")]
    assert records[0].access_event["path"] == "<unmatched>"
    assert "secret-token" not in RequestLogFormatter().format(records[0])


def test_openapi_is_valid_and_matches_application():
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("export_openapi", root / "scripts/export-openapi.py")
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    settings = Settings(
        _env_file=None, db_host="unused", db_port=5432, db_user="unused",
        db_password="unused", db_name="unused", jwt_secret="test-only-secret-" * 3,
    )
    actual = exporter.build_schema(settings)
    saved = yaml.safe_load((root / "openapi.yaml").read_text(encoding="utf-8"))
    validate(saved)
    assert saved == actual
    assert "Error" in saved["components"]["schemas"]
    assert saved["components"]["securitySchemes"]["bearerAuth"]["bearerFormat"] == "JWT"
    assert "/api/v1/events/{event_id}" in saved["paths"]

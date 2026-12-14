import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from internal.controller.api import create_api_router
from internal.controller.auth import get_current_actor
from internal.controller.errors import install_error_handlers
from internal.controller.middleware import RequestLogFormatter
from internal.domain.errors import AlreadyExistsError, ConflictError, InvalidInputError, NotFoundError
from internal.domain.models import Actor, Event, Venue
from internal.service.events import EventService
from internal.service.venues import VenueService


@pytest.fixture
def api():
    venues, events = Mock(spec=VenueService), Mock(spec=EventService)
    venues.list.return_value = []
    venues.create.return_value = Venue(
        name="Hall", address="Street", id=uuid4(), created_at=datetime.now(UTC),
    )
    def create_event(**data):
        actor = data.pop("actor")
        return Event(**data, organizer_id=actor.user_id, id=uuid4(), created_at=datetime.now(UTC))
    events.create.side_effect = create_event
    app = FastAPI()
    install_error_handlers(app)
    app.dependency_overrides[get_current_actor] = lambda: Actor(uuid4(), "admin")
    app.include_router(create_api_router(venues, events))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, venues, events


def event_body():
    return dict(venue_id=str(uuid4()), title="Концерт",
                starts_at="2030-12-20T19:00:00Z", price=1500)


def check_error(response, status, code):
    assert response.status_code == status
    body = response.json()["error"]
    assert body["code"] == code
    assert body["requestId"] == response.headers["X-Request-ID"]
    UUID(body["requestId"])
    assert datetime.fromisoformat(body["timestamp"]).utcoffset() == timedelta(0)
    return body


def test_all_invalid_fields_returned_before_service(api):
    client, _, events = api
    response = client.post("/api/v1/events", json=event_body() | {"title": "   ", "price": -10})
    body = check_error(response, 400, "VALIDATION_ERROR")
    assert {item["field"] for item in body["details"]} == {"title", "price"}
    events.create.assert_not_called()


@pytest.mark.parametrize("method,url", [
    ("post", "/api/v1/venues"), ("put", f"/api/v1/venues/{uuid4()}"),
])
def test_venue_constraints_for_post_and_put(api, method, url):
    client, venues, _ = api
    response = getattr(client, method)(url, json={"name": " ", "address": "x" * 256})
    body = check_error(response, 400, "VALIDATION_ERROR")
    assert {item["field"] for item in body["details"]} == {"name", "address"}
    venues.create.assert_not_called()
    venues.update.assert_not_called()


def test_relation_between_fields(api):
    client, _, events = api
    response = client.post("/api/v1/events", json=event_body() | {"ends_at": "2030-12-20T18:00:00Z"})
    body = check_error(response, 400, "VALIDATION_ERROR")
    assert body["details"] == [{"field": "ends_at", "issue": "must be later than starts_at"}]
    events.create.assert_not_called()


def test_relation_compares_actual_instants_with_timezones(api):
    client, _, _ = api
    response = client.post("/api/v1/events", json=event_body() | {
        "starts_at": "2030-12-20T19:00:00+03:00", "ends_at": "2030-12-20T17:00:00Z",
    })
    assert response.status_code == 201


def test_missing_numeric_field_differs_from_zero(api):
    client, _, events = api
    data = event_body()
    del data["price"]
    missing = check_error(client.post("/api/v1/events", json=data), 400, "VALIDATION_ERROR")
    assert missing["details"][0]["field"] == "price"
    events.create.assert_not_called()
    zero = client.post("/api/v1/events", json=data | {"price": 0})
    assert zero.status_code == 201


@pytest.mark.parametrize("change", [
    {"role": "admin"}, {"price": "1500"}, {"price": True}, {"title": 12},
])
def test_unknown_fields_and_wrong_types(api, change):
    client, _, events = api
    check_error(client.post("/api/v1/events", json=event_body() | change), 400, "MALFORMED_JSON")
    events.create.assert_not_called()


def test_malformed_json(api):
    client, venues, _ = api
    response = client.post("/api/v1/venues", content='{"name":', headers={"Content-Type": "application/json"})
    check_error(response, 400, "MALFORMED_JSON")
    venues.create.assert_not_called()


@pytest.mark.parametrize("query,field", [
    ("limit=1000", "limit"), ("limit=0", "limit"), ("offset=-1", "offset"),
    ("limit=abc", "limit"), ("offset=abc", "offset"),
])
def test_query_validation(api, query, field):
    client, venues, _ = api
    body = check_error(client.get("/api/v1/venues?" + query), 400, "VALIDATION_ERROR")
    assert body["details"][0]["field"] == field
    venues.list.assert_not_called()


def test_invalid_path_identifier(api):
    client, venues, _ = api
    body = check_error(client.get("/api/v1/venues/abc"), 400, "VALIDATION_ERROR")
    assert body["details"][0]["field"] == "venue_id"
    venues.get.assert_not_called()


@pytest.mark.parametrize("error,code,status", [
    (NotFoundError("missing"), "NOT_FOUND", 404),
    (ConflictError("conflict"), "CONFLICT", 409),
    (AlreadyExistsError("duplicate"), "CONFLICT", 409),
    (InvalidInputError("business rule"), "INVALID_INPUT", 400),
])
def test_domain_errors(api, error, code, status):
    client, venues, _ = api
    venues.get.side_effect = error
    check_error(client.get(f"/api/v1/venues/{uuid4()}"), status, code)


def test_unknown_route_and_wrong_method(api):
    client, _, _ = api
    check_error(client.get("/api/v1/unknown"), 404, "NOT_FOUND")
    response = client.patch("/api/v1/venues")
    check_error(response, 405, "METHOD_NOT_ALLOWED")
    assert response.headers["Allow"]


def test_internal_error_hidden_but_correlated_with_log(api, caplog):
    client, venues, _ = api
    venues.get.side_effect = RuntimeError('relation "private_table" does not exist')
    with caplog.at_level(logging.INFO):
        response = client.get(f"/api/v1/venues/{uuid4()}")
    body = check_error(response, 500, "INTERNAL_ERROR")
    assert body["message"] == "internal server error"
    assert "private_table" not in response.text and "Traceback" not in response.text
    records = [r for r in caplog.records if r.request_id == body["requestId"]]
    assert any(r.exc_info and "private_table" in str(r.exc_info[1]) for r in records)
    record = next(r for r in records if r.exc_info)
    lines = RequestLogFormatter("%(message)s").format(record).splitlines()
    assert all(f"[requestId={body['requestId']}]" in line for line in lines)


def test_success_headers_and_unique_request_ids(api):
    client, _, _ = api
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: client.get("/api/v1/venues"), range(8)))
    assert all(r.status_code == 200 for r in results)
    assert len({r.headers["X-Request-ID"] for r in results}) == 8
    deleted = client.delete(f"/api/v1/venues/{uuid4()}")
    assert deleted.status_code == 204 and deleted.content == b""
    UUID(deleted.headers["X-Request-ID"])


@pytest.mark.parametrize("change,field", [
    ({"title": "x" * 201}, "title"),
    ({"price": 1.001}, "price"),
    ({"price": 100000000}, "price"),
    ({"starts_at": "2030-01-01T10:00:00"}, "starts_at"),
])
def test_database_bounds_and_timezone(api, change, field):
    client, _, events = api
    body = check_error(client.post("/api/v1/events", json=event_body() | change), 400, "VALIDATION_ERROR")
    assert any(item["field"] == field for item in body["details"])
    events.create.assert_not_called()


def test_client_cannot_inject_request_id(api):
    client, _, _ = api
    response = client.get("/api/v1/unknown", headers={"X-Request-ID": "untrusted"})
    body = check_error(response, 404, "NOT_FOUND")
    assert body["requestId"] != "untrusted"


def test_openapi_documents_actual_errors(api):
    client, _, _ = api
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/api/v1/venues"]["post"]["responses"]
    assert "400" in responses and "422" not in responses
    assert "X-Request-ID" in responses["201"]["headers"]
    assert "error" in schema["components"]["schemas"]["Error"]["properties"]


def test_health_failure_returns_readiness_diagnostics():
    from internal.controller.health import create_health_router
    from internal.service.health import HealthService, HealthStatus
    service = Mock(spec=HealthService)
    service.get_status.return_value = HealthStatus(
        status="DOWN", db="DOWN", app="Test", version="1", environment="test", uptime=1,
    )
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(create_health_router(service))
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 503
        assert response.json()["status"] == response.json()["db"] == "DOWN"
        UUID(response.headers["X-Request-ID"])

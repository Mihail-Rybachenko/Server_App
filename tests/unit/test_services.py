from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from internal.controller.api import create_api_router
from internal.controller.auth import get_current_actor
from internal.controller.errors import install_error_handlers
from internal.domain.errors import ConflictError, ForbiddenError, InvalidInputError, NotFoundError
from internal.domain.models import Actor, Event, User, Venue
from internal.repository.interfaces import EventRepository, UserRepository, VenueRepository
from internal.service.events import EventService
from internal.service.venues import VenueService


NOW = datetime(2030, 1, 1, tzinfo=UTC)


def service_data(data):
    return {key: value for key, value in data.items() if key != "organizer_id"} | {
        "actor": Actor(data["organizer_id"], "user"),
    }


@pytest.fixture
def context():
    events = Mock(spec=EventRepository)
    venues = Mock(spec=VenueRepository)
    users = Mock(spec=UserRepository)
    users.get_by_id.return_value = User(
        id=uuid4(), email="organizer@example.com", full_name="Organizer",
        password_hash="never-expose", role="organizer",
    )
    service = EventService(events, venues, users, clock=lambda: NOW)
    data = dict(venue_id=uuid4(), organizer_id=users.get_by_id.return_value.id,
                title="Концерт", starts_at=NOW + timedelta(days=1), price=Decimal("500.00"))
    return service, events, venues, users, data


def test_create_success(context):
    service, events, venues, users, data = context
    events.create.side_effect = lambda event: replace(event, id=uuid4(), created_at=NOW)
    result = service.create(**service_data(data))
    assert result.status == "draft" and result.id
    venues.get_by_id.assert_called_once_with(data["venue_id"])
    users.get_by_id.assert_called_once_with(data["organizer_id"])
    events.create.assert_called_once()


@pytest.mark.parametrize("changes", [
    {"starts_at": NOW}, {"starts_at": NOW - timedelta(seconds=1)},
    {"starts_at": NOW.replace(tzinfo=None)}, {"price": Decimal("-1")},
    {"price": Decimal("NaN")}, {"price": Decimal("1.001")},
    {"price": Decimal("100000000")}, {"title": "   "},
])
def test_invalid_input_never_reaches_repository(context, changes):
    service, events, venues, users, data = context
    with pytest.raises(InvalidInputError):
        service.create(**service_data(data | changes))
    events.create.assert_not_called()
    venues.get_by_id.assert_not_called()
    users.get_by_id.assert_not_called()


def test_missing_venue(context):
    service, events, venues, _, data = context
    venues.get_by_id.side_effect = NotFoundError("venue not found")
    with pytest.raises(NotFoundError):
        service.create(**service_data(data))
    events.create.assert_not_called()


def test_authenticated_user_owns_new_draft(context):
    service, events, _, users, data = context
    users.get_by_id.return_value.role = "user"
    events.create.side_effect = lambda event: event
    result = service.create(**service_data(data))
    assert result.organizer_id == data["organizer_id"]
    assert result.status == "draft"


@pytest.mark.parametrize("status,starts_at", [
    ("cancelled", NOW + timedelta(days=1)),
    ("finished", NOW + timedelta(days=1)), ("published", NOW),
])
def test_cancel_rejects_invalid_state(context, status, starts_at):
    service, events, _, _, data = context
    event = Event(**(data | {"status": status, "starts_at": starts_at}), id=uuid4())
    events.get_by_id.return_value = event
    with pytest.raises(ConflictError):
        service.cancel(event.id, actor=Actor(event.organizer_id, "user"))
    events.cancel.assert_not_called()


def test_cancel_success(context):
    service, events, _, _, data = context
    event = Event(**data, id=uuid4())
    events.get_by_id.return_value = event
    events.cancel.return_value = replace(event, status="cancelled")
    assert service.cancel(event.id, actor=Actor(event.organizer_id, "user")).status == "cancelled"
    events.cancel.assert_called_once_with(event.id, "draft", NOW)


def test_owner_can_delete_cancelled_future_event(context):
    service, events, _, _, data = context
    event = Event(**data, id=uuid4(), status="cancelled")
    events.get_by_id.return_value = event
    service.delete(event.id, actor=Actor(event.organizer_id, "user"))
    events.delete.assert_called_once_with(event.id)


def test_other_user_cannot_delete_event(context):
    service, events, _, _, data = context
    event = Event(**data, id=uuid4())
    events.get_by_id.return_value = event
    with pytest.raises(ForbiddenError):
        service.delete(event.id, actor=Actor(uuid4(), "user"))
    events.delete.assert_not_called()


def test_published_event_cannot_be_deleted(context):
    service, events, _, _, data = context
    event = Event(**data, id=uuid4(), status="published")
    events.get_by_id.return_value = event
    with pytest.raises(ConflictError):
        service.delete(event.id, actor=Actor(event.organizer_id, "user"))
    events.delete.assert_not_called()


def test_venue_normalization_and_pagination():
    repo = Mock(spec=VenueRepository)
    service = VenueService(repo)
    service.create("  Зал  ", "  Адрес  ")
    assert repo.create.call_args.args[0].name == "Зал"
    service.list(500, -3)
    repo.list.assert_called_once_with(100, 0)
    with pytest.raises(InvalidInputError):
        service.update(uuid4(), " ", "Адрес")
    repo.update.assert_not_called()


def test_http_error_mapping_and_dto(context):
    service, _, venues, _, _ = context
    app = FastAPI()
    install_error_handlers(app)
    app.dependency_overrides[get_current_actor] = lambda: Actor(uuid4(), "admin")
    app.include_router(create_api_router(VenueService(venues), service))
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/api/v1/venues/not-a-uuid").status_code == 400
        assert client.post("/api/v1/venues", json={}).status_code == 400
        venues.get_by_id.side_effect = NotFoundError("missing")
        assert client.get(f"/api/v1/venues/{uuid4()}").status_code == 404
        venues.create.side_effect = RuntimeError("secret-database-password")
        result = client.post("/api/v1/venues", json={"name": "Hall", "address": "Street"})
        assert result.status_code == 500
        assert "secret-database-password" not in result.text
        assert set(result.json()) == {"error"}
        assert result.json()["error"]["requestId"] == result.headers["X-Request-ID"]


def test_http_response_does_not_expose_extra_fields(context):
    service, _, venues, _, _ = context
    venues.create.return_value = SimpleNamespace(id=uuid4(), name="Hall", address="Street",
                                                created_at=NOW, password_hash="secret")
    app = FastAPI()
    app.dependency_overrides[get_current_actor] = lambda: Actor(uuid4(), "admin")
    app.include_router(create_api_router(VenueService(venues), service))
    with TestClient(app) as client:
        result = client.post("/api/v1/venues", json={"name": "Hall", "address": "Street"})
        assert result.status_code == 201 and result.headers["Location"]
        assert "password_hash" not in result.json()

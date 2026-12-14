import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from internal.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
)
from internal.domain.models import Event, User, Venue
from internal.repository.database import DatabasePool
from internal.repository.postgres.event_repository import PostgresEventRepository
from internal.repository.postgres.user_repository import PostgresUserRepository
from internal.repository.postgres.venue_repository import PostgresVenueRepository


pytestmark = pytest.mark.integration


@pytest.fixture(scope="session")
def database() -> DatabasePool:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.fail("TEST_DATABASE_URL is required for integration tests")
    from psycopg.conninfo import conninfo_to_dict
    if not conninfo_to_dict(dsn)["dbname"].endswith("_test"):
        pytest.fail("Refusing to clean a database without the _test suffix")
    pool = DatabasePool(dsn, max_connections=5)
    pool.connect()
    yield pool
    pool.close()


@pytest.fixture(autouse=True)
def clean_database(database: DatabasePool):
    with database.connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "TRUNCATE tickets, events, seats, venues, users RESTART IDENTITY CASCADE"
            )
    yield
    with database.connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "TRUNCATE tickets, events, seats, venues, users RESTART IDENTITY CASCADE"
            )


@pytest.fixture
def repositories(database: DatabasePool):
    return (
        PostgresUserRepository(database),
        PostgresVenueRepository(database),
        PostgresEventRepository(database),
    )


def make_user(email: str, role: str = "user") -> User:
    return User(
        email=email,
        password_hash="test-password-hash",
        full_name="Test User",
        role=role,
    )


def test_user_create_get_and_public_representation(repositories):
    users, _, _ = repositories
    created = users.create(make_user("first@example.com"))

    assert created.id is not None
    assert created.created_at is not None
    assert users.get_by_id(created.id) == created
    assert users.get_by_email(created.email) == created
    assert "password_hash" not in created.to_public_dict()


def test_user_not_found_and_invalid_identifier(repositories):
    users, _, _ = repositories

    with pytest.raises(NotFoundError):
        users.get_by_id(uuid4())
    with pytest.raises(InvalidInputError):
        users.get_by_id("not-a-uuid")


def test_duplicate_email_returns_already_exists(repositories):
    users, _, _ = repositories
    users.create(make_user("duplicate@example.com"))

    with pytest.raises(AlreadyExistsError):
        users.create(make_user("duplicate@example.com"))


def test_get_by_email_resists_sql_injection(repositories):
    users, _, _ = repositories
    users.create(make_user("safe@example.com"))

    with pytest.raises(NotFoundError):
        users.get_by_email("' OR '1'='1")


def test_list_is_paginated_and_delete_is_checked(repositories):
    users, _, _ = repositories
    for index in range(5):
        users.create(make_user(f"page-{index}@example.com"))

    first_page = users.list(limit=2, offset=0)
    second_page = users.list(limit=2, offset=2)

    assert len(first_page) == 2
    assert len(second_page) == 2
    assert {user.id for user in first_page}.isdisjoint(
        {user.id for user in second_page}
    )

    deleted_id = first_page[0].id
    users.delete(deleted_id)
    with pytest.raises(NotFoundError):
        users.get_by_id(deleted_id)
    with pytest.raises(NotFoundError):
        users.delete(deleted_id)


def test_venue_update_and_unique_name(repositories):
    _, venues, _ = repositories
    created = venues.create(Venue(name="Main Hall", address="First Street"))
    updated = venues.update(
        Venue(id=created.id, name="Main Hall", address="Second Street")
    )

    assert updated.address == "Second Street"
    assert venues.get_by_id(created.id) == updated
    with pytest.raises(AlreadyExistsError):
        venues.create(Venue(name="Main Hall", address="Other Address"))


def test_event_crud_and_foreign_key_conflict(repositories):
    users, venues, events = repositories
    organizer = users.create(make_user("organizer@example.com", role="organizer"))
    venue = venues.create(Venue(name="Concert Hall", address="Music Avenue"))
    event = events.create(
        Event(
            venue_id=venue.id,
            organizer_id=organizer.id,
            title="Autumn Concert",
            description="Integration test event",
            starts_at=datetime.now(UTC) + timedelta(days=7),
            price=Decimal("1500.00"),
            status="published",
        )
    )

    assert event.id is not None
    assert event.created_at is not None
    assert event.price == Decimal("1500.00")
    assert events.get_by_id(event.id) == event
    assert events.list(limit=10, offset=0) == [event]

    with pytest.raises(ConflictError):
        venues.delete(venue.id)

    events.delete(event.id)
    with pytest.raises(NotFoundError):
        events.get_by_id(event.id)


def test_event_check_constraint_returns_invalid_input(repositories):
    users, venues, events = repositories
    organizer = users.create(make_user("owner@example.com", role="organizer"))
    venue = venues.create(Venue(name="Small Hall", address="Side Street"))

    with pytest.raises(InvalidInputError):
        events.create(
            Event(
                venue_id=venue.id,
                organizer_id=organizer.id,
                title="Invalid Price Event",
                starts_at=datetime.now(UTC) + timedelta(days=1),
                price=Decimal("-1.00"),
            )
        )


def test_rest_acceptance(repositories):
    """All nine acceptance scenarios through HTTP and real PostgreSQL."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from internal.controller.api import create_api_router
    from internal.controller.errors import install_error_handlers
    from internal.service.events import EventService
    from internal.service.venues import VenueService

    users, venues, events = repositories
    organizer = users.create(make_user("acceptance@example.com", role="organizer"))
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(create_api_router(
        VenueService(venues), EventService(events, venues, users, lambda: datetime.now(UTC)),
    ))
    with TestClient(app) as client:
        created = client.post("/api/v1/venues", json={"name": "Концертный зал", "address": "Адрес"})
        assert created.status_code == 201 and created.headers["Location"]
        venue_url = created.headers["Location"]
        print("П1:", created.status_code, venue_url, created.json())
        assert client.get(venue_url).json() == created.json()
        assert client.post("/api/v1/venues", json={"name": "Концертный зал", "address": "Адрес"}).status_code == 409
        page = client.get("/api/v1/venues?limit=2&offset=0")
        assert page.status_code == 200 and len(page.json()) <= 2
        updated = client.put(venue_url, json={"name": "Новый зал", "address": "Новый адрес"})
        assert updated.status_code == 200 and updated.json()["address"] == "Новый адрес"
        assert client.get(f"/api/v1/venues/{uuid4()}").status_code == 404
        data = dict(venue_id=created.json()["id"], organizer_id=str(organizer.id),
                    title="Концерт", starts_at=(datetime.now(UTC) + timedelta(days=7)).isoformat(),
                    price=1500)
        event = client.post("/api/v1/events", json=data)
        assert event.status_code == 201 and event.json()["status"] == "draft"
        assert client.get(event.headers["Location"]).json() == event.json()
        invalid = client.post("/api/v1/events", json=data | {"starts_at": "2000-01-01T10:00:00Z"})
        assert invalid.status_code == 400
        print("П6:", invalid.status_code, invalid.json())
        buyer = users.create(make_user("buyer@example.com"))
        conflict = client.post("/api/v1/events", json=data | {"organizer_id": str(buyer.id)})
        assert conflict.status_code == 409
        print("П7:", conflict.status_code, conflict.json())
        assert client.delete(venue_url).status_code == 409
        cancel_url = event.headers["Location"] + "/cancel"
        assert client.post(cancel_url).json()["status"] == "cancelled"
        assert client.post(cancel_url).status_code == 409
        assert client.get(event.headers["Location"]).json()["status"] == "cancelled"
        spare = client.post("/api/v1/venues", json={"name": "Удалить", "address": "Адрес"})
        deleted = client.delete(spare.headers["Location"])
        assert deleted.status_code == 204 and deleted.content == b""
        assert client.get(spare.headers["Location"]).status_code == 404
        print("П1-П9: все проверки пройдены")


def test_event_end_time_roundtrip_and_cancel(repositories):
    users, venues, events = repositories
    owner = users.create(make_user("period@example.com", role="organizer"))
    venue = venues.create(Venue(name="Period Hall", address="Street"))
    starts = datetime.now(UTC) + timedelta(days=1)
    created = events.create(Event(
        venue_id=venue.id, organizer_id=owner.id, title="Period",
        starts_at=starts, ends_at=starts + timedelta(hours=2), price=Decimal("10.00"),
    ))
    assert events.get_by_id(created.id).ends_at == created.ends_at
    assert events.list(10, 0)[0].ends_at == created.ends_at
    assert events.cancel(created.id, "draft", datetime.now(UTC)).ends_at == created.ends_at


def test_database_rejects_invalid_event_period(repositories):
    users, venues, events = repositories
    owner = users.create(make_user("bad-period@example.com", role="organizer"))
    venue = venues.create(Venue(name="Bad Period Hall", address="Street"))
    starts = datetime.now(UTC) + timedelta(days=1)
    with pytest.raises(InvalidInputError):
        events.create(Event(
            venue_id=venue.id, organizer_id=owner.id, title="Bad Period",
            starts_at=starts, ends_at=starts, price=Decimal("10.00"),
        ))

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

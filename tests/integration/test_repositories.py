import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from pathlib import Path
import runpy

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
                "TRUNCATE admin_audit, tickets, events, seats, venues, users RESTART IDENTITY CASCADE"
            )
    yield
    with database.connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "TRUNCATE admin_audit, tickets, events, seats, venues, users RESTART IDENTITY CASCADE"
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
    from internal.controller.auth import get_current_actor
    from internal.domain.models import Actor
    from internal.controller.errors import install_error_handlers
    from internal.service.events import EventService
    from internal.service.venues import VenueService

    users, venues, events = repositories
    organizer = users.create(make_user("acceptance@example.com", role="organizer"))
    app = FastAPI()
    install_error_handlers(app)
    app.dependency_overrides[get_current_actor] = lambda: Actor(organizer.id, "admin")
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
        data = dict(venue_id=created.json()["id"],
                    title="Концерт", starts_at=(datetime.now(UTC) + timedelta(days=7)).isoformat(),
                    price=1500)
        event = client.post("/api/v1/events", json=data)
        assert event.status_code == 201 and event.json()["status"] == "draft"
        assert client.get(event.headers["Location"]).json() == event.json()
        invalid = client.post("/api/v1/events", json=data | {"starts_at": "2000-01-01T10:00:00Z"})
        assert invalid.status_code == 400
        print("П6:", invalid.status_code, invalid.json())
        conflict = client.delete(venue_url)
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


def test_authentication_and_ownership_with_postgres(repositories, database):
    import secrets
    from argon2 import PasswordHasher
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from internal.controller.api import create_api_router
    from internal.controller.auth import create_auth_router
    from internal.controller.errors import install_error_handlers
    from internal.service.auth import AuthService, TokenManager
    from internal.service.events import EventService
    from internal.service.venues import VenueService

    users, venues, events = repositories
    auth = AuthService(users, TokenManager(secrets.token_urlsafe(48), 3600),
                       PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1))
    app = FastAPI()
    app.state.auth_service = auth
    install_error_handlers(app)
    app.include_router(create_auth_router(auth))
    app.include_router(create_api_router(VenueService(venues), EventService(
        events, venues, users, lambda: datetime.now(UTC),
    )))
    with TestClient(app) as client:
        accounts = {}
        for name in ("owner", "other", "admin"):
            body = dict(email=f"{name}@example.com", password="Integration-pass-123", full_name=name)
            response = client.post("/api/v1/auth/register", json=body)
            assert response.status_code == 201 and response.json()["role"] == "user"
            assert "password" not in response.text
            accounts[name] = response.json()
        stored = users.get_by_email("OWNER@example.com")
        assert stored.password_hash.startswith("$argon2id$")
        duplicate = client.post("/api/v1/auth/register", json={
            "email": "OWNER@example.com", "password": "Other-password-123", "full_name": "Duplicate",
        })
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "CONFLICT"
        with database.connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("UPDATE users SET role='admin' WHERE id=%s", (accounts["admin"]["id"],))
        headers = {}
        for name in accounts:
            result = client.post("/api/v1/auth/login", json={
                "email": accounts[name]["email"], "password": "Integration-pass-123",
            })
            assert result.status_code == 200
            headers[name] = {"Authorization": "Bearer " + result.json()["access_token"]}
        assert client.get("/api/v1/venues").status_code == 401
        assert client.get("/api/v1/venues", headers={"Authorization": "Bearer invalid.token"}).status_code == 401
        body = {"name": "Security Hall", "address": "Street"}
        assert client.post("/api/v1/venues", json=body, headers=headers["owner"]).status_code == 403
        venue = client.post("/api/v1/venues", json=body, headers=headers["admin"])
        assert venue.status_code == 201
        event = client.post("/api/v1/events", headers=headers["owner"], json={
            "venue_id": venue.json()["id"], "title": "Owned draft",
            "starts_at": (datetime.now(UTC) + timedelta(days=10)).isoformat(), "price": 100,
        })
        assert event.status_code == 201
        assert event.json()["organizer_id"] == accounts["owner"]["id"]
        url = event.headers["Location"]
        assert client.get(url, headers=headers["owner"]).status_code == 200
        assert client.get(url, headers=headers["other"]).status_code == 403
        assert client.post(url+"/cancel", headers=headers["other"]).status_code == 403
        assert client.get(url, headers=headers["admin"]).status_code == 200
        assert client.post(url+"/cancel", headers=headers["admin"]).status_code == 200
        assert events.get_by_id(event.json()["id"]).status == "cancelled"


@pytest.fixture
def live_client(database):
    """Full real composition: HTTP -> DTO -> JWT -> Service -> Repository -> PostgreSQL."""
    import secrets
    from fastapi.testclient import TestClient
    from psycopg.conninfo import conninfo_to_dict
    from internal.config.settings import Settings
    params = conninfo_to_dict(os.environ["TEST_DATABASE_URL"])
    settings = Settings(
        _env_file=None, db_host=params["host"], db_port=int(params["port"]),
        db_user=params["user"], db_password=params["password"], db_name=params["dbname"],
        app_env="test", jwt_secret=secrets.token_urlsafe(48), db_max_conns=3,
    )
    root = Path(__file__).resolve().parents[2]
    create_app = runpy.run_path(str(root / "cmd/app/main.py"))["create_app"]
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_ticket_race_audit_cursor_and_sessions(live_client, database):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    client = live_client
    base = "/api/v1"
    def sign_in(name, admin=False):
        body = dict(email=name+"@example.com", password="Example-test-pass", full_name=name)
        uid = client.post(base+"/auth/register", json=body).json()["id"]
        if admin:
            with database.connection() as conn:
                conn.execute("UPDATE users SET role='admin' WHERE id=%s", (uid,))
        body.pop("full_name")
        session = client.post(base+"/auth/login", json=body).json()
        return {"Authorization": "Bearer "+session["access_token"]}, session["refresh_token"], uid

    admin, _, uid = sign_in("manager", True)
    buyer, refresh, _ = sign_in("buyer")
    other, _, _ = sign_in("visitor")
    venues = base+"/venues"
    for name in ("One", "Two"):
        created = client.post(venues, headers=admin, json=dict(name=name, address="Street"))
        assert created.status_code == 201
    url = created.headers["Location"]
    first = client.get(venues+"?limit=1", headers=buyer)
    second = client.get(venues, params={"cursor": first.headers["X-Next-Cursor"]}, headers=buyer)
    assert [row["name"] for row in second.json()] == ["One"]
    assert client.get(venues+"?cursor=bad", headers=buyer).status_code == 400
    row = dict(row_label="A", count=2)
    assert client.post(url+"/seats", headers=buyer, json=row).status_code == 403
    assert client.post(url+"/seats", headers=admin, json=row).status_code == 201
    data = dict(venue_id=created.json()["id"], title="Concert",
                starts_at=(datetime.now(UTC)+timedelta(days=7)).isoformat(), price=125)
    event = client.post(base+"/events", headers=buyer, json=data).headers["Location"]
    assert client.get(base+"/catalog", headers=other).json() == []
    assert client.post(event+"/publish", headers=other).status_code == 403
    assert client.post(event+"/publish", headers=buyer).status_code == 200
    assert len(client.get(base+"/catalog", headers=other).json()) == 1
    seats = client.get(event+"/seats", headers=buyer).json()
    barrier = Barrier(2)

    def buy(headers):
        barrier.wait(timeout=5)
        return client.post(event+"/tickets", headers=headers, json={"seat_id": seats[0]["id"]})

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(buy, [buyer, other]))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert len(client.get(event+"/seats", headers=buyer).json()) == 1
    mine = [client.get(base+"/tickets", headers=h).json() for h in (buyer, other)]
    assert sorted(map(len, mine)) == [0, 1]
    assert (mine[0]+mine[1])[0]["price_paid"] == "125.00"
    assert client.post(event+"/cancel", headers=buyer).status_code == 200
    winner = buyer if mine[0] else other
    assert client.get(base+"/tickets", headers=winner).json()[0]["status"] == "cancelled"
    assert client.get(base+"/admin/audit", headers=buyer).status_code == 403
    logs = client.get(base+"/admin/audit", headers=admin).json()
    assert any(r["actor_id"] == uid and r["request_id"] == created.headers["X-Request-ID"]
               and r["after_data"]["name"] == "Two" for r in logs)
    assert all(r["actor_id"] == uid for r in logs)
    old = {"refresh_token": refresh}
    rotated = client.post(base+"/auth/refresh", json=old).json()
    assert client.post(base+"/auth/refresh", json=old).status_code == 401
    renewed = {"Authorization": "Bearer "+rotated["access_token"]}
    assert client.get(venues, headers=renewed).status_code == 200
    assert client.post(base+"/auth/logout", json={"refresh_token": rotated["refresh_token"]}).status_code == 204
    for headers in [buyer, renewed]:
        assert client.get(venues, headers=headers).status_code == 401


def test_end_to_end_event_lifecycle_with_application_factory(live_client, database):
    client = live_client
    def register(name):
        body = dict(email=f"{name}@example.com", password="End-to-end-password-123", full_name=name)
        response = client.post("/api/v1/auth/register", json=body)
        assert response.status_code == 201
        return response.json()

    def login(name):
        response = client.post("/api/v1/auth/login", json={
            "email": f"{name}@example.com", "password": "End-to-end-password-123",
        })
        assert response.status_code == 200
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    admin = register("e2e-admin")
    with database.connection() as connection:
        connection.execute("UPDATE users SET role='admin' WHERE id=%s", (admin["id"],))
    admin_headers = login("e2e-admin")
    venue = client.post("/api/v1/venues", headers=admin_headers,
                        json={"name": "E2E Hall", "address": "Street"})
    assert venue.status_code == 201
    venue_url = venue.headers["Location"]
    owner = register("e2e-owner")
    owner_headers = login("e2e-owner")
    data = dict(venue_id=venue.json()["id"], title="End-to-end event",
                starts_at=(datetime.now(UTC)+timedelta(days=7)).isoformat(), price=1500)
    event = client.post("/api/v1/events", headers=owner_headers, json=data)
    assert event.status_code == 201
    assert event.json()["organizer_id"] == owner["id"]
    url = event.headers["Location"]
    assert client.get(url, headers=owner_headers).json() == event.json()
    assert client.get("/api/v1/venues?limit=2", headers=owner_headers).status_code == 200
    invalid = client.post("/api/v1/events", headers=owner_headers,
                          json=data | {"starts_at": "2000-01-01T10:00:00Z"})
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "INVALID_INPUT"
    register("e2e-other")
    other_headers = login("e2e-other")
    # Listing enforces ownership in SQL; filtering happens before pagination.
    assert client.get("/api/v1/events").status_code == 401
    assert client.get("/api/v1/events", headers=other_headers).json() == []
    assert [row["id"] for row in client.get("/api/v1/events", headers=owner_headers).json()] == [event.json()["id"]]
    assert [row["id"] for row in client.get("/api/v1/events", headers=admin_headers).json()] == [event.json()["id"]]
    other_event = client.post("/api/v1/events", headers=other_headers,
                              json=data | {"title": "Other user's event"})
    assert other_event.status_code == 201
    own_page = client.get("/api/v1/events?limit=1&offset=0", headers=owner_headers)
    assert [row["id"] for row in own_page.json()] == [event.json()["id"]]
    assert client.get("/api/v1/events?limit=1&offset=1", headers=owner_headers).json() == []
    assert len(client.get("/api/v1/events", headers=admin_headers).json()) == 2
    assert client.delete(other_event.headers["Location"], headers=other_headers).status_code == 204
    assert client.get(url, headers=other_headers).status_code == 403
    assert client.delete(url, headers=other_headers).status_code == 403
    cancelled = client.post(url+"/cancel", headers=owner_headers)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    conflict = client.post(url+"/cancel", headers=owner_headers)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "CONFLICT"
    deleted = client.delete(url, headers=owner_headers)
    assert deleted.status_code == 204 and deleted.content == b""
    assert client.get(url, headers=owner_headers).status_code == 404
    assert client.delete(venue_url, headers=admin_headers).status_code == 204
    with database.connection() as connection:
        assert connection.execute("SELECT count(*) FROM events").fetchone()[0] == 0
    health = client.get("/api/v1/health")
    assert health.status_code == 200 and health.json()["db"] == "UP"

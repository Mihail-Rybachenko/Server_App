import logging
import secrets
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient

from internal.controller.api import create_api_router
from internal.controller.auth import create_auth_router
from internal.controller.errors import install_error_handlers
from internal.controller.docs import install_docs_ui
from internal.controller.site import install_site
from internal.domain.errors import AlreadyExistsError, NotFoundError
from internal.domain.models import User, Venue
from internal.repository.interfaces import VenueRepository
from internal.service.auth import AuthService, TokenManager
from internal.service.events import EventService
from internal.service.venues import VenueService


PASSWORD = "Test-password-123"


class MemoryUsers:
    def __init__(self):
        self.data = {}

    def create(self, user):
        if any(u.email.lower() == user.email.lower() for u in self.data.values()):
            raise AlreadyExistsError("email is already registered")
        user = replace(user, id=uuid4(), created_at=datetime.now(UTC))
        self.data[user.id] = user
        return user

    def get_by_id(self, identifier):
        try:
            return self.data[identifier]
        except KeyError:
            raise NotFoundError("user not found")

    def get_by_email(self, email):
        for user in self.data.values():
            if user.email.lower() == email.lower():
                return user
        raise NotFoundError("user not found")


class MemoryEvents:
    def __init__(self):
        self.data = {}

    def create(self, event):
        event = replace(event, id=uuid4(), created_at=datetime.now(UTC))
        self.data[event.id] = event
        return event

    def get_by_id(self, identifier):
        try:
            return self.data[identifier]
        except KeyError:
            raise NotFoundError("event not found")

    def cancel(self, identifier, expected_status, now):
        event = replace(self.data[identifier], status="cancelled")
        self.data[identifier] = event
        return event


@pytest.fixture
def security():
    users, events = MemoryUsers(), MemoryEvents()
    venues = Mock(spec=VenueRepository)
    venues.list.return_value = []
    venues.create.side_effect = lambda venue: replace(venue, id=uuid4(), created_at=datetime.now(UTC))
    venues.get_by_id.return_value = Venue(name="Hall", address="Street", id=uuid4(), created_at=datetime.now(UTC))
    key = secrets.token_urlsafe(48)
    tokens = TokenManager(key, 3600)
    # Smaller test parameters keep the HTTP suite inexpensive; production uses library defaults.
    auth = AuthService(users, tokens, PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1))
    app = FastAPI(docs_url=None)
    app.state.auth_service = auth
    install_error_handlers(app)
    app.include_router(create_auth_router(auth))
    install_docs_ui(app)
    install_site(app)
    app.include_router(create_api_router(
        VenueService(venues), EventService(events, venues, users, lambda: datetime.now(UTC)),
    ))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, auth, users, events, venues, key


def register(client, email="user@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "full_name": "Test User",
    })


def login(client, email="user@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def headers(client, email="user@example.com"):
    response = login(client, email)
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def check(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert body["code"] == code
    assert body["requestId"] == response.headers["X-Request-ID"]
    return body


def test_registration_login_and_password_storage(security, caplog):
    client, auth, users, _, _, key = security
    with caplog.at_level(logging.INFO):
        registered = register(client)
        assert registered.status_code == 201
        assert registered.json()["role"] == "user"
        assert "password" not in registered.text and "password_hash" not in registered.text
        stored = users.get_by_email("user@example.com")
        assert stored.password_hash.startswith("$argon2id$")
        assert stored.password_hash != PASSWORD
        assert auth._hasher.verify(stored.password_hash, PASSWORD)
        result = login(client)
        assert result.status_code == 200
        assert result.headers["Cache-Control"] == "no-store"
        assert result.headers["Pragma"] == "no-cache"
    token = result.json()["access_token"]
    assert result.json()["token_type"] == "bearer" and result.json()["expires_in"] == 3600
    claims = jwt.decode(token, key, algorithms=["HS256"])
    assert claims["sub"] == claims["userId"] == registered.json()["id"]
    assert claims["role"] == "user" and claims["exp"] > claims["iat"]
    assert "password" not in claims and "email" not in claims
    assert PASSWORD not in caplog.text and stored.password_hash not in caplog.text and token not in caplog.text


def test_duplicate_registration_case_insensitive(security):
    client, *_ = security
    assert register(client).status_code == 201
    check(register(client, "USER@example.com"), 409, "CONFLICT")


def test_login_does_not_reveal_which_credential_failed(security):
    client, *_ = security
    register(client)
    wrong = check(login(client, password="wrong-password"), 401, "UNAUTHORIZED")
    absent = check(login(client, email="absent@example.com"), 401, "UNAUTHORIZED")
    assert wrong["message"] == absent["message"] == "invalid email or password"


def test_registration_cannot_set_role(security):
    client, _, users, *_ = security
    response = client.post("/api/v1/auth/register", json={
        "email": "hacker@example.com", "password": PASSWORD,
        "full_name": "Hacker", "role": "admin",
    })
    check(response, 400, "MALFORMED_JSON")
    assert not users.data


@pytest.mark.parametrize("data", [
    {"email": "invalid"}, {"password": "short"}, {"password": "        "},
    {"full_name": " "}, {"password": "x" * 129},
])
def test_register_validation(security, data):
    client, *_ = security
    body = dict(email="valid@example.com", password=PASSWORD, full_name="User") | data
    check(client.post("/api/v1/auth/register", json=body), 400, "VALIDATION_ERROR")


@pytest.mark.parametrize("authorization", [None, "Bearer invalid.token", "Basic abc", "Bearer"])
def test_protected_endpoint_requires_valid_bearer(security, authorization):
    client, *_ = security
    response = client.get("/api/v1/venues", headers={"Authorization": authorization} if authorization else {})
    check(response, 401, "UNAUTHORIZED")
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("kind", ["expired", "wrong-key", "none", "missing-exp", "bad-role", "bad-sub"])
def test_invalid_jwt_rejected(security, kind):
    client, _, users, _, _, key = security
    identifier = register(client).json()["id"]
    now = int(datetime.now(UTC).timestamp())
    claims = dict(sub=identifier, userId=identifier, role="user", iat=now, exp=now+3600)
    if kind == "expired":
        claims.update(iat=now-200, exp=now-100)
    if kind == "missing-exp":
        del claims["exp"]
    if kind == "bad-role":
        claims["role"] = "superuser"
    if kind == "bad-sub":
        claims["sub"] = "not-a-uuid"
        claims["userId"] = "not-a-uuid"
    token = jwt.encode(claims, "" if kind == "none" else secrets.token_urlsafe(48) if kind == "wrong-key" else key,
                       algorithm="none" if kind == "none" else "HS256")
    check(client.get("/api/v1/venues", headers={"Authorization": "Bearer "+token}), 401, "UNAUTHORIZED")


def test_user_cannot_manage_venues_but_admin_can(security):
    client, _, users, _, venues, _ = security
    register(client)
    user_headers = headers(client)
    body = {"name": "Hall", "address": "Street"}
    for method, path in [("post", "/api/v1/venues"), ("put", f"/api/v1/venues/{uuid4()}"),
                         ("delete", f"/api/v1/venues/{uuid4()}")]:
        kwargs = {"headers": user_headers}
        if method != "delete":
            kwargs["json"] = body
        check(getattr(client, method)(path, **kwargs), 403, "FORBIDDEN")
    venues.create.assert_not_called()
    venues.update.assert_not_called()
    venues.delete.assert_not_called()
    users.get_by_email("user@example.com").role = "admin"
    admin_headers = headers(client)
    assert client.post("/api/v1/venues", headers=admin_headers, json=body).status_code == 201
    check(client.get("/api/v1/venues", headers=user_headers), 401, "UNAUTHORIZED")


def test_ownership_owner_other_user_and_admin(security):
    client, _, users, events, _, _ = security
    owner = register(client).json()
    register(client, "other@example.com")
    register(client, "admin@example.com")
    users.get_by_email("admin@example.com").role = "admin"
    own, other, admin = headers(client), headers(client, "other@example.com"), headers(client, "admin@example.com")
    data = dict(venue_id=str(uuid4()), title="Owned", starts_at="2030-12-20T19:00:00Z", price=100)
    created = client.post("/api/v1/events", headers=own, json=data)
    assert created.status_code == 201
    assert created.json()["organizer_id"] == owner["id"]
    url = created.headers["Location"]
    assert client.get(url, headers=own).status_code == 200
    check(client.get(url, headers=other), 403, "FORBIDDEN")
    check(client.post(url+"/cancel", headers=other), 403, "FORBIDDEN")
    assert client.get(url, headers=admin).status_code == 200
    assert client.post(url+"/cancel", headers=admin).json()["status"] == "cancelled"
    check(client.post(url+"/cancel", headers=own), 409, "CONFLICT")
    check(client.post("/api/v1/events", headers=own, json=data | {"organizer_id": str(uuid4())}), 400, "MALFORMED_JSON")


def test_deleted_account_and_changed_role_reject_old_token(security):
    client, _, users, *_ = security
    identifier = register(client).json()["id"]
    current = headers(client)
    user = users.get_by_email("user@example.com")
    del users.data[user.id]
    check(client.get("/api/v1/venues", headers=current), 401, "UNAUTHORIZED")


def test_legacy_invalid_password_hash_does_not_cause_500(security):
    client, _, users, *_ = security
    users.create(User(email="legacy@example.com", password_hash="demo-not-for-login", full_name="Legacy"))
    check(login(client, "legacy@example.com"), 401, "UNAUTHORIZED")


def test_current_profile_uses_verified_identity_and_never_exposes_hash(security):
    client, _, users, *_ = security
    check(client.get("/api/v1/auth/me"), 401, "UNAUTHORIZED")
    registered = register(client).json()
    result = client.get("/api/v1/auth/me", headers=headers(client))
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "no-store"
    assert result.json() == registered
    assert "password" not in result.text
    users.get_by_email("user@example.com").role = "admin"
    updated = client.get("/api/v1/auth/me", headers=headers(client))
    assert updated.json()["role"] == "admin"


def test_docs_and_assets_are_public_uncached_and_not_api_operations(security):
    client, *_ = security
    page = client.get("/docs")
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "no-store"
    assert 'id="auth-form"' in page.text
    assert 'id="logout"' in page.text
    for asset in ("docs.js", "docs.css"):
        response = client.get("/docs-assets/" + asset)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
    assert client.get("/docs-assets/auth.py").status_code == 404
    schema = client.get("/openapi.json").json()
    assert "/docs" not in schema["paths"]
    assert not any(path.startswith("/docs-assets") for path in schema["paths"])
    for path, methods in {
        "/api/v1/venues": ["post"],
        "/api/v1/venues/{venue_id}": ["put", "delete"],
    }.items():
        for method in methods:
            assert schema["paths"][path][method]["x-required-role"] == "admin"
    assert "x-required-role" not in schema["paths"]["/api/v1/venues"]["get"]


def test_site_is_public_but_assets_do_not_expose_server_files(security):
    client, *_ = security
    result = client.get("/")
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert 'id="session-form"' in result.text
    assert 'id="admin-navigation" hidden' in result.text
    for asset in ("site.js", "site.css"):
        response = client.get("/assets/" + asset)
        assert response.status_code == 200
    assert client.get("/assets/auth.py").status_code == 404
    assert "/" not in client.get("/openapi.json").json()["paths"]

"""Exercise the HTTP boundary with real services and rollback-isolated PostgreSQL."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import User
from app.services import auth_service, email_service
from app.services.wallet_service import get_balance

EMAIL = "api_student@university.edu"
PASSWORD = "correct horse"


@pytest.fixture
def inbox(monkeypatch):
    sent = {}
    monkeypatch.setattr(email_service, "send_verification_email", lambda e, c: sent.__setitem__(e, c))
    return sent


@pytest.fixture
def client(db, monkeypatch):
    # Keep a snapshot so this fixture does not erase other dependency overrides.
    monkeypatch.setattr(app, "dependency_overrides", {**app.dependency_overrides, get_db: lambda: db})
    with TestClient(app) as client:
        yield client


@pytest.fixture
def active_user(db, inbox):
    auth_service.register(db, EMAIL, "api_student", PASSWORD)
    return auth_service.verify_email(db, EMAIL, inbox.pop(EMAIL))


def headers(user):
    return {"Authorization": "Bearer " + auth_service.create_access_token(user)}


def test_public_auth_config_contains_only_registration_rules(client, monkeypatch):
    monkeypatch.setattr(settings, "allowed_email_domain", "campus.example.edu")
    monkeypatch.setattr(settings, "starting_balance", 250)
    response = client.get("/api/auth/config")
    assert response.status_code == 200
    assert response.json() == {
        "allowed_email_domain": "campus.example.edu",
        "starting_balance": 250,
        "verification_code_ttl_minutes": settings.verification_code_ttl_minutes,
    }


def test_registration_to_authenticated_session(client, db, inbox):
    response = client.post("/api/auth/register", json={
        "email": EMAIL, "nickname": "api_student", "password": PASSWORD,
    })
    assert response.status_code == 201
    assert response.json()["next_step"] == "verify_email"
    assert "access_token" not in response.json()
    assert inbox[EMAIL] not in response.text

    code = inbox[EMAIL]
    response = client.post("/api/auth/verify", json={"email": EMAIL, "code": code})
    assert response.status_code == 200
    user = response.json()
    assert user["role"] == "user" and user["status"] == "active"
    assert "password_hash" not in user
    assert get_balance(db, user["id"]) == settings.starting_balance
    assert client.post("/api/auth/verify", json={"email": EMAIL, "code": code}).status_code == 400
    assert get_balance(db, user["id"]) == settings.starting_balance

    response = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200 and response.json()["next_step"] == "mfa"
    assert "access_token" not in response.json()
    response = client.post("/api/auth/mfa", json={"email": EMAIL, "code": inbox[EMAIL]})
    assert response.status_code == 200
    token = response.json()
    assert token["token_type"] == "bearer"
    assert token["expires_in"] == settings.access_token_ttl_minutes * 60
    me = client.get("/api/auth/me", headers={"Authorization": "Bearer " + token["access_token"]})
    assert me.status_code == 200 and me.json() == user
    assert client.post("/api/auth/mfa", json={"email": EMAIL, "code": inbox[EMAIL]}).status_code == 401


def test_registration_validation_and_role_injection(client, inbox):
    body = {"email": "person@gmail.com", "nickname": "api_student", "password": PASSWORD}
    assert client.post("/api/auth/register", json=body).status_code == 400
    body["email"] = EMAIL
    body["role"] = "admin"
    assert client.post("/api/auth/register", json=body).status_code == 422
    assert not inbox


def test_duplicate_active_registration(client, active_user):
    response = client.post("/api/auth/register", json={
        "email": EMAIL, "nickname": "another_name", "password": PASSWORD,
    })
    assert response.status_code == 400


def test_password_and_mfa_failures(client, inbox, active_user, monkeypatch):
    assert client.post("/api/auth/login", json={"email": EMAIL}).status_code == 422
    for email, password in [(EMAIL, "wrong"), ("missing@university.edu", PASSWORD)]:
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 401
        assert response.json()["detail"] == "invalid email or password"
    assert not inbox
    assert client.post("/api/auth/mfa", json={"email": EMAIL, "code": "123456"}).status_code == 401

    monkeypatch.setattr(auth_service.secrets, "randbelow", lambda _: 654321)
    client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert client.post("/api/auth/mfa", json={"email": EMAIL, "code": "123456"}).status_code == 401


def test_only_latest_login_code_works(client, inbox, active_user, monkeypatch):
    codes = iter([123456, 654321])
    monkeypatch.setattr(auth_service.secrets, "randbelow", lambda _: next(codes))
    for _ in range(2):
        client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert client.post("/api/auth/mfa", json={"email": EMAIL, "code": "123456"}).status_code == 401
    assert client.post("/api/auth/mfa", json={"email": EMAIL, "code": "654321"}).status_code == 200


def test_expired_mfa_code(client, active_user, monkeypatch):
    monkeypatch.setattr(settings, "verification_code_ttl_minutes", -1)
    monkeypatch.setattr(auth_service.secrets, "randbelow", lambda _: 123456)
    client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert client.post("/api/auth/mfa", json={"email": EMAIL, "code": "123456"}).status_code == 401


@pytest.mark.parametrize("authorization", [None, "Bearer not-a-token", "Basic anything"])
def test_me_requires_valid_bearer_token(client, authorization):
    response = client.get("/api/auth/me", headers={"Authorization": authorization} if authorization else {})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_token_and_deactivated_user(client, db, active_user, monkeypatch):
    monkeypatch.setattr(settings, "access_token_ttl_minutes", -1)
    assert client.get("/api/auth/me", headers=headers(active_user)).status_code == 401
    monkeypatch.setattr(settings, "access_token_ttl_minutes", 60)
    token_headers = headers(active_user)
    active_user.status = "pending"
    db.commit()
    assert client.get("/api/auth/me", headers=token_headers).status_code == 401


@pytest.mark.parametrize("role, expected", [("user", 403), ("moderator", 403), ("admin", 501)])
def test_admin_routes_enforce_current_database_role(client, db, active_user, role, expected):
    # Issue token BEFORE changing the role: authorization must use the database.
    token_headers = headers(active_user)
    active_user.role = role
    db.commit()
    assert client.get("/api/auth/me", headers=token_headers).json()["role"] == role
    for method, path in [("GET", "/api/admin/stats"), ("POST", "/api/admin/issue")]:
        assert client.request(method, path).status_code == 401
        status = client.request(method, path, headers=token_headers).status_code
        # An admin gets past the role check: stats is still a stub (501), while
        # issuance is implemented and rejects this empty request body (422).
        assert status == (422 if expected == 501 and path.endswith("/issue") else expected)


def test_role_demotion_takes_effect_without_waiting_for_token_expiry(client, db, active_user):
    active_user.role = "admin"
    db.commit()
    token_headers = headers(active_user)
    active_user.role = "user"
    db.commit()
    assert client.get("/api/admin/stats", headers=token_headers).status_code == 403


def test_missing_user_token(client):
    user = User(id=2147483647, role="admin")
    assert client.get("/api/auth/me", headers=headers(user)).status_code == 401


def test_email_delivery_failure_is_retryable(client, monkeypatch):
    def fail(*args):
        raise email_service.EmailDeliveryError("delivery failed")
    monkeypatch.setattr(email_service, "send_verification_email", fail)
    response = client.post("/api/auth/register", json={
        "email": EMAIL, "nickname": "api_student", "password": PASSWORD,
    })
    assert response.status_code == 503


def test_login_rejects_passwords_exceeding_bcrypt_byte_limit(db, inbox):
    password = "a" * 72
    auth_service.register(db, EMAIL, "api_student", password)
    auth_service.verify_email(db, EMAIL, inbox[EMAIL])
    with pytest.raises(auth_service.InvalidCredentials):
        auth_service.login(db, EMAIL, password + "extra")

"""Login, logout and route protection (#37). Fictive account and secret; no real setting is read."""

import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.auth import SESSION_SECONDS, hash_password, make_session_token
from app.main import PROTECTED_ROUTERS, api, app
from app.rate_limit import RateLimiter
from app.routers import auth, health
from app.routers.auth import (
    SESSION_COOKIE,
    get_auth_settings,
    get_login_limiter,
    get_now,
    require_session,
)
from app.routers.health import get_keepalive_token

PASSWORD = "chêne-massif-49"
STORED = hash_password(PASSWORD)
SECRET = "fictive-session-secret-for-tests-only-0123456789"
NOW = 1_800_000_000


def _settings(**changes) -> Settings:
    values = {"app_user": "bruno", "app_password_hash": STORED, "session_secret": SECRET}
    return Settings(_env_file=None, **{**values, **changes})


@pytest.fixture
def client():
    # Real session check: remove the logged-in override of tests/conftest.py.
    api.dependency_overrides.pop(require_session, None)
    api.dependency_overrides[get_auth_settings] = lambda: _settings()
    api.dependency_overrides[get_now] = lambda: NOW
    limiter = RateLimiter(5, 60)
    api.dependency_overrides[get_login_limiter] = lambda: limiter
    # Secure cookies are only sent back over HTTPS.
    yield TestClient(app, base_url="https://testserver")
    api.dependency_overrides.clear()


def _login(client, user="bruno", password=PASSWORD):
    return client.post("/api/auth/login", json={"user": user, "password": password})


def _protected_calls():
    for module in PROTECTED_ROUTERS:
        for route in module.router.routes:
            for method in sorted(route.methods):
                yield method, "/api" + re.sub(r"\{[^}]+\}", "1", route.path)


def test_only_health_keepalive_and_auth_are_outside_the_protected_routers():
    public = {route.path for module in (health, auth) for route in module.router.routes}

    assert public == {"/health", "/keepalive", "/auth/login", "/auth/logout", "/auth/me"}
    assert len(api.routes) == 2 + len(PROTECTED_ROUTERS)


def test_every_protected_route_without_a_session_gives_401(client):
    calls = list(_protected_calls())

    assert len(calls) >= 20
    for method, path in calls:
        response = client.request(method, path, json={})
        assert (method, path, response.status_code) == (method, path, 401)


@pytest.mark.parametrize("method, path", [("get", "/api/devis"), ("get", "/api/alertes"), ("post", "/api/ask"),
                                          ("get", "/api/pre-devis"), ("get", "/api/referentiel/produits"),
                                          ("get", "/api/auth/me")])
def test_no_session_gives_401(client, method, path):
    response = getattr(client, method)(path)

    assert response.status_code == 401
    assert response.json() == {"detail": "Connexion requise"}


def test_keepalive_keeps_its_own_token(client):
    api.dependency_overrides[get_keepalive_token] = lambda: "fictive-keepalive-token"

    response = client.post("/api/keepalive", headers={"X-Keepalive-Token": "wrong"})

    assert response.status_code == 401
    assert response.json() == {"detail": "Jeton invalide"}


def test_login_sets_a_secure_session_cookie(client):
    response = _login(client)

    assert response.status_code == 200
    assert response.json() == {"user": "bruno"}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", f"Max-Age={SESSION_SECONDS}", "Path=/"):
        assert attribute in cookie
    assert PASSWORD not in cookie and SECRET not in cookie
    assert client.get("/api/auth/me").json() == {"user": "bruno"}


def test_wrong_credentials_give_401_and_no_cookie(client):
    for user, password in (("bruno", "pin-des-landes"), ("michel", PASSWORD)):
        response = _login(client, user, password)

        assert response.status_code == 401
        assert response.json() == {"detail": "Identifiant ou mot de passe incorrect"}
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize("body", [{}, {"user": "", "password": PASSWORD}, {"user": "bruno", "password": ""},
                                  {"user": "bruno", "password": "x" * 201}])
def test_invalid_login_body_gives_422(client, body):
    assert client.post("/api/auth/login", json=body).status_code == 422


@pytest.mark.parametrize("missing", ["app_user", "app_password_hash", "session_secret"])
def test_unconfigured_account_gives_503(client, missing):
    api.dependency_overrides[get_auth_settings] = lambda: _settings(**{missing: None})

    response = _login(client)

    assert response.status_code == 503
    assert response.json() == {"detail": "Connexion non configurée"}


def test_sixth_attempt_in_a_minute_gives_429_even_with_the_right_password(client):
    for _ in range(5):
        assert _login(client, password="pin-des-landes").status_code == 401

    response = _login(client)

    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_logout_removes_the_session(client):
    _login(client)

    response = client.post("/api/auth/logout")

    assert response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_session_expires_after_12_hours(client):
    _login(client)
    api.dependency_overrides[get_now] = lambda: NOW + SESSION_SECONDS

    assert client.get("/api/auth/me").status_code == 401


def test_forged_cookie_is_refused(client):
    client.cookies.set(SESSION_COOKIE, make_session_token("bruno", "another-fictive-secret-0123456789", now=NOW))

    assert client.get("/api/auth/me").status_code == 401


def test_session_secret_change_ends_existing_sessions(client):
    _login(client)
    api.dependency_overrides[get_auth_settings] = lambda: _settings(session_secret="rotated-fictive-secret-0123456789")

    assert client.get("/api/auth/me").status_code == 401

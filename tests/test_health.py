import pytest
from fastapi.testclient import TestClient

from app.main import api, app
from app.routers.health import (
    get_heartbeat_writer,
    get_keepalive_token,
    get_neo4j_probe,
    get_postgres_probe,
)

client = TestClient(app)


def _override(postgres: bool = True, neo4j: bool = True) -> None:
    api.dependency_overrides[get_postgres_probe] = lambda: (lambda: postgres)
    api.dependency_overrides[get_neo4j_probe] = lambda: (lambda: neo4j)


def teardown_function() -> None:
    api.dependency_overrides.clear()


def test_health_ok_when_both_services_are_up():
    _override(postgres=True, neo4j=True)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"postgres": True, "neo4j": True, "status": "ok"}


def test_health_degraded_when_a_service_is_down():
    _override(postgres=True, neo4j=False)

    response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"postgres": True, "neo4j": False, "status": "degraded"}


TOKEN = "test-token"


def _keepalive_configured(writer=lambda: "2026-12-17T10:00:00Z", token=TOKEN) -> None:
    api.dependency_overrides[get_heartbeat_writer] = lambda: writer
    api.dependency_overrides[get_keepalive_token] = lambda: token


def test_keepalive_returns_heartbeat_timestamp():
    _keepalive_configured()

    response = client.post("/api/keepalive", headers={"X-Keepalive-Token": TOKEN})

    assert response.status_code == 200
    assert response.json() == {"heartbeat_at": "2026-12-17T10:00:00Z"}


def test_keepalive_returns_503_when_neo4j_fails():
    def failing_writer() -> str:
        raise RuntimeError("Neo4j is not configured")

    _keepalive_configured(writer=failing_writer)

    response = client.post("/api/keepalive", headers={"X-Keepalive-Token": TOKEN})

    assert response.status_code == 503
    assert response.json() == {"detail": "Neo4j indisponible"}


@pytest.mark.parametrize("headers", [{}, {"X-Keepalive-Token": "wrong"}, {"X-Keepalive-Token": ""}])
def test_keepalive_rejects_missing_or_wrong_token(headers):
    written = []
    _keepalive_configured(writer=lambda: written.append(1) or "x")

    response = client.post("/api/keepalive", headers=headers)

    assert response.status_code == 401
    assert response.json() == {"detail": "Jeton invalide"}
    assert written == []


@pytest.mark.parametrize("server_token", [None, ""])
def test_keepalive_fails_closed_when_server_token_is_not_configured(server_token):
    written = []
    _keepalive_configured(writer=lambda: written.append(1) or "x", token=server_token)

    response = client.post("/api/keepalive", headers={"X-Keepalive-Token": ""})

    assert response.status_code == 503
    assert response.json() == {"detail": "Keep-alive non configuré"}
    assert written == []


def test_keepalive_rejects_get():
    response = client.get("/api/keepalive")

    assert response.status_code == 405


def test_unknown_api_path_returns_json_404():
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize("path", ["/api/docs", "/api/redoc", "/api/openapi.json", "/docs", "/openapi.json"])
def test_api_documentation_is_not_public(path):
    # Decision #37: the documentation would list every route.
    response = client.get(path)

    assert response.status_code == 404


def test_frontend_is_served_at_root():
    response = client.get("/")

    assert response.status_code == 200
    assert "Atelier de Bruno" in response.text


def test_login_page_tells_visitors_how_to_get_access():
    response = client.get("/")

    assert "demandez les identifiants à l'auteur du projet" in response.text

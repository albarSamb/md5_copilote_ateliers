from fastapi.testclient import TestClient

from app.main import api, app
from app.routers.health import get_heartbeat_writer, get_neo4j_probe, get_postgres_probe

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


def test_keepalive_returns_heartbeat_timestamp():
    api.dependency_overrides[get_heartbeat_writer] = lambda: (lambda: "2026-12-17T10:00:00Z")

    response = client.post("/api/keepalive")

    assert response.status_code == 200
    assert response.json() == {"heartbeat_at": "2026-12-17T10:00:00Z"}


def test_keepalive_returns_503_when_neo4j_fails():
    def failing_writer() -> str:
        raise RuntimeError("Neo4j is not configured")

    api.dependency_overrides[get_heartbeat_writer] = lambda: failing_writer

    response = client.post("/api/keepalive")

    assert response.status_code == 503
    assert response.json() == {"detail": "Neo4j indisponible"}


def test_keepalive_rejects_get():
    response = client.get("/api/keepalive")

    assert response.status_code == 405


def test_unknown_api_path_returns_json_404():
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_openapi_docs_are_served():
    response = client.get("/api/docs")

    assert response.status_code == 200


def test_frontend_is_served_at_root():
    response = client.get("/")

    assert response.status_code == 200
    assert "Ateliers Michel" in response.text

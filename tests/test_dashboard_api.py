"""Dashboard routes on an in-memory SQLite database (same dataset as test_dashboard.py)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.dashboard_queries import SqlDashboardRepository
from app.db_load import load_planning, load_quotes
from app.domain.planning import clean_planning
from app.domain.quotes import clean_quotes
from app.ingest.quotes import QuoteWorkbook
from app.main import api, app
from app.routers import dashboard as dashboard_router
from app.routers.dashboard import get_dashboard_repository, get_today
from tests.test_dashboard import INSTALLS, QUOTES

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)
TODAY = date(2026, 1, 7)  # Wednesday of ISO week 2


@pytest.fixture
def engine():
    # Sync routes run in a worker thread: the single in-memory connection must be shareable.
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


@pytest.fixture
def loaded(engine):
    load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes(QUOTES, {})))
    load_planning(engine, clean_planning(INSTALLS, {}))
    api.dependency_overrides[get_dashboard_repository] = lambda: SqlDashboardRepository(engine)
    api.dependency_overrides[get_today] = lambda: TODAY
    yield
    api.dependency_overrides.clear()


def test_kpis_route(loaded):
    response = client.get("/api/dashboard/kpis")

    assert response.status_code == 200
    body = response.json()
    assert body["signed"] == {"count": 3, "amount_ht": 4500.0}
    assert body["signature_rate_decided"] == {"rate": 0.75, "signed": 3, "base": 4}
    assert body["signature_rate_with_status"]["rate"] == 0.3333


def test_monthly_route_defaults_to_2026(loaded):
    response = client.get("/api/dashboard/ca-mensuel")

    assert response.status_code == 200
    body = response.json()
    assert body["year"] == 2026
    assert body["months"][0]["signed_amount_ht"] == 3000.0
    assert len(body["months"]) == 12


def test_week_route_defaults_to_the_current_week(loaded):
    response = client.get("/api/dashboard/chantiers")

    assert response.status_code == 200
    body = response.json()
    assert (body["year"], body["week"], body["start"], body["end"]) == (2026, 2, "2026-01-05", "2026-01-11")
    assert [i["excel_row"] for i in body["installs"]] == [4, 3]
    assert body["installs"][1]["team"] == ["Kevin", "Théo"]
    assert body["planned_hours"] == 24.0


def test_week_route_with_an_explicit_week(loaded):
    response = client.get("/api/dashboard/chantiers", params={"year": 2026, "week": 3})

    assert [i["date"] for i in response.json()["installs"]] == ["2026-01-12"]


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/dashboard/ca-mensuel", {"year": 1999}),
        ("/api/dashboard/ca-mensuel", {"year": "deux"}),
        ("/api/dashboard/chantiers", {"week": 0}),
        ("/api/dashboard/chantiers", {"week": 54}),
        ("/api/dashboard/chantiers", {"year": 2025, "week": 53}),  # 2025 has 52 ISO weeks
    ],
)
def test_invalid_parameters_give_422(loaded, path, params):
    assert client.get(path, params=params).status_code == 422


def test_tables_not_loaded_give_503(engine):
    api.dependency_overrides[get_dashboard_repository] = lambda: SqlDashboardRepository(engine)
    try:
        for path in ("/api/dashboard/kpis", "/api/dashboard/ca-mensuel", "/api/dashboard/chantiers"):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json() == {"detail": "Base de données indisponible"}
    finally:
        api.dependency_overrides.clear()


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(dashboard_router, "get_engine", lambda: None)

    assert client.get("/api/dashboard/kpis").status_code == 503

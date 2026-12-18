"""Reconciliation, install hours and accounting quality routes (same dataset as test_reconciliation.py)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.accounting_queries import SqlAccountingRepository
from app.dashboard_queries import SqlDashboardRepository
from app.db_load import load_accounting, load_planning, load_quotes
from app.domain.accounting import clean_entries
from app.domain.planning import clean_planning
from app.domain.quotes import clean_quotes
from app.ingest.quotes import QuoteWorkbook
from app.main import api, app
from app.routers import dashboard as dashboard_router
from app.routers.dashboard import get_accounting_repository, get_dashboard_repository
from tests.test_dashboard import INSTALLS, QUOTES
from tests.test_reconciliation import ENTRIES

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)
ROUTES = ("/api/dashboard/rapprochement", "/api/dashboard/heures", "/api/compta/qualite")


@pytest.fixture
def engine():
    # Sync routes run in a worker thread: the single in-memory connection must be shareable.
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


def _use(engine):
    api.dependency_overrides[get_accounting_repository] = lambda: SqlAccountingRepository(engine)
    api.dependency_overrides[get_dashboard_repository] = lambda: SqlDashboardRepository(engine)


@pytest.fixture
def loaded(engine):
    load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes(QUOTES, {})))
    load_planning(engine, clean_planning(INSTALLS, {}))
    load_accounting(engine, clean_entries(ENTRIES))
    _use(engine)
    yield
    api.dependency_overrides.clear()


def test_reconciliation_route(loaded):
    response = client.get("/api/dashboard/rapprochement")

    assert response.status_code == 200
    body = response.json()
    assert (body["signed_ht"], body["invoiced"], body["collected"]) == (4500.0, 4200.5, 1200.0)
    assert [c["client"] for c in body["clients"]] == ["M. Arnaud", "Mme Blanc", "Mme Zola"]


def test_install_hours_route(loaded):
    response = client.get("/api/dashboard/heures")

    assert response.status_code == 200
    assert response.json()["gap_hours"] == 6.0


def test_accounting_quality_route(loaded):
    response = client.get("/api/compta/qualite")

    assert response.status_code == 200
    body = response.json()
    assert body["entries_with_anomaly"] == 7
    assert [r["line"] for r in body["rejected"]] == [16, 17]


def test_tables_not_loaded_give_503(engine):
    _use(engine)
    try:
        for path in ROUTES:
            response = client.get(path)
            assert response.status_code == 503, path
            assert response.json() == {"detail": "Base de données indisponible"}
    finally:
        api.dependency_overrides.clear()


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(dashboard_router, "get_engine", lambda: None)

    for path in ROUTES:
        assert client.get(path).status_code == 503, path

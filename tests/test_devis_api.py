"""Quote routes, tested on an in-memory SQLite database loaded from a fictive workbook."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.db_load import load_quotes
from app.ingest.quotes import read_quote_workbook
from app.main import api, app
from app.quote_queries import SqlQuoteRepository
from app.routers import devis as devis_router
from app.routers.devis import get_quote_repository
from tests.fake_workbooks import QUOTE_ROWS, TARIFF_ROWS, write_quote_workbook

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)

ROWS = QUOTE_ROWS + [
    ["2026/3", "20/04/2026", "Copro Résidence des Tilleuls", "Angers", "Fenêtre PVC 2 vantaux", 1224, "10",
     None, 2, None],
]


@pytest.fixture
def engine():
    # Sync routes run in a worker thread: the single in-memory connection must be shareable.
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


def _use(engine):
    api.dependency_overrides[get_quote_repository] = lambda: SqlQuoteRepository(engine)


@pytest.fixture
def loaded(engine, tmp_path):
    load_quotes(engine, read_quote_workbook(write_quote_workbook(tmp_path / "suivi.xlsx", ROWS, TARIFF_ROWS)))
    _use(engine)
    yield
    api.dependency_overrides.clear()


def _numbers(response):
    assert response.status_code == 200, response.text
    return [item["number"] for item in response.json()["items"]]


def test_list_quotes_returns_cleaned_quotes_with_sources_lines_and_anomalies(loaded):
    response = client.get("/api/devis")

    body = response.json()
    assert body["total"] == 3
    assert _numbers(response) == ["D2026-001", "D2026-002", "D2026-003"]
    second = body["items"][1]
    assert second["date"] == "2026-03-03"
    assert second["date_source"] == "3/03"
    assert second["client"] == "M. Leroy"
    assert second["amount_ht"] == 1300.0
    assert second["vat_rate"] is None and second["vat_source"] == "?"
    assert second["status"] == "signe" and second["status_source"] == "ok"
    assert second["excel_row"] == 5
    assert second["lines"] == [
        {"position": 1, "designation": "Fenêtre PVC 2 vantaux", "tariff_ref": "FEN-PVC-2V"},
        {"position": 2, "designation": "Store banne", "tariff_ref": None},
    ]
    assert second["anomalies"] == ["article_inconnu", "date_sans_annee", "statut_interprete", "tva_inconnue"]
    third = body["items"][2]
    assert third["client_kind"] == "copropriete"
    assert third["reminders"] == 2


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"status": "signe"}, ["D2026-001", "D2026-002"]),
        ({"status": "absent"}, ["D2026-003"]),
        ({"status": "perdu"}, []),
        ({"client": "LEROY"}, ["D2026-002"]),
        ({"client": "residence"}, ["D2026-003"]),
        # Punctuation is dropped by normalization: "%" is no LIKE wildcard, it is no filter at all.
        ({"client": "%"}, ["D2026-001", "D2026-002", "D2026-003"]),
        ({"client": "le_roy"}, []),
        ({"date_from": "2026-03-01"}, ["D2026-002", "D2026-003"]),
        ({"date_from": "2026-03-01", "date_to": "2026-03-31"}, ["D2026-002"]),
        ({"status": "signe", "client": "durand"}, ["D2026-001"]),
    ],
)
def test_list_quotes_filters(loaded, params, expected):
    assert _numbers(client.get("/api/devis", params=params)) == expected


def test_list_quotes_paginates_and_keeps_the_total(loaded):
    response = client.get("/api/devis", params={"limit": 1, "offset": 1})

    assert _numbers(response) == ["D2026-002"]
    assert response.json()["total"] == 3


@pytest.mark.parametrize(
    "params",
    [
        {"status": "inconnu"},
        {"date_from": "2026-05-01", "date_to": "2026-04-01"},
        {"date_from": "pas une date"},
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
        {"client": "x" * 101},
    ],
)
def test_list_quotes_rejects_invalid_parameters(loaded, params):
    assert client.get("/api/devis", params=params).status_code == 422


def test_quality_report(loaded):
    response = client.get("/api/devis/qualite")

    assert response.status_code == 200
    body = response.json()
    assert body["quotes"] == 3
    assert body["quotes_without_anomaly"] == 1
    assert {item["code"]: item["quotes"] for item in body["anomalies"]} == {
        "article_inconnu": ["D2026-002"],
        "date_sans_annee": ["D2026-002"],
        "statut_absent": ["D2026-003"],
        "statut_interprete": ["D2026-002"],
        "tva_inconnue": ["D2026-002"],
    }
    assert body["excluded_rows"] == [
        {"excel_row": 6, "number": "D2026-002", "kind": "doublon",
         "reason": "doublon marqué, identique à la ligne 5"}
    ]


def test_empty_database(engine, tmp_path):
    load_quotes(engine, read_quote_workbook(write_quote_workbook(tmp_path / "vide.xlsx", [], [])))
    _use(engine)
    try:
        assert client.get("/api/devis").json() == {"total": 0, "items": []}
        assert client.get("/api/devis/qualite").json() == {
            "quotes": 0, "quotes_without_anomaly": 0, "anomalies": [], "excluded_rows": []
        }
    finally:
        api.dependency_overrides.clear()


def test_quotes_not_loaded_yet_gives_503(engine):
    _use(engine)
    try:
        for path in ("/api/devis", "/api/devis/qualite"):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json() == {"detail": "Base de données indisponible"}
    finally:
        api.dependency_overrides.clear()


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(devis_router, "get_engine", lambda: None)

    response = client.get("/api/devis")

    assert response.status_code == 503
    assert response.json() == {"detail": "Base de données indisponible"}

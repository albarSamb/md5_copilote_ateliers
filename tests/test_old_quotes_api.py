"""Old PDF quotes (step 10): loading, GET /api/devis-anciens and the loader script report. Fictive data only."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.db_load import load_old_quotes
from app.domain.old_quotes import OldQuote, OldQuoteLine, TrackedQuote, check_old_quote
from app.main import api, app
from app.old_quote_queries import SqlOldQuoteRepository
from app.routers import devis_anciens as old_quote_router
from app.routers.devis_anciens import get_old_quote_repository
from scripts.load_old_quotes import report

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)

QUOTE = OldQuote(
    file_name="devis_Martin_1", number="D12", client="M. Martin", city="Angers",
    lines=(OldQuoteLine(Decimal("2"), "Porte bois", Decimal("1500.00")),
           OldQuoteLine(Decimal("1"), "Volet", Decimal("300.00"))),
    install_label="Pose incluse ?", install_amount=None, total_ht=Decimal("1800.00"), vat_rate=Decimal("20"),
    vat=Decimal("360.00"), total_ttc=Decimal("2160.00"), certificate_missing=False,
)
TRACKED = [TrackedQuote("D2026-012", "M. Martin", Decimal("1800.00"), Decimal("20"))]


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


@pytest.fixture
def use(engine):
    api.dependency_overrides[get_old_quote_repository] = lambda: SqlOldQuoteRepository(engine)
    yield engine
    api.dependency_overrides.clear()


def test_load_twice_gives_the_same_rows(engine):
    checked = [(QUOTE, check_old_quote(QUOTE, [], TRACKED))]

    assert load_old_quotes(engine, checked) == {"devis_anciens": 1, "devis_ancien_lignes": 2,
                                                "devis_ancien_anomalies": 3}
    assert load_old_quotes(engine, checked)["devis_anciens"] == 1


def test_route_returns_quotes_with_lines_and_anomalies(use):
    load_old_quotes(use, [(QUOTE, check_old_quote(QUOTE, [], TRACKED))])

    response = client.get("/api/devis-anciens")

    assert response.status_code == 200
    quote = response.json()["quotes"][0]
    assert (quote["number"], quote["canonical_number"], quote["client"]) == ("D12", "D2026-012", "M. Martin")
    assert (quote["total_ht"], quote["computed_total_ht"], quote["install_amount"]) == (1800.0, 1800.0, None)
    assert quote["lines"][0] == {"position": 1, "quantity": 2.0, "label": "Porte bois", "amount_ht": 1500.0}
    assert [a["code"] for a in quote["anomalies"]] == [
        "designation_hors_tarif", "designation_hors_tarif", "pose_non_chiffree"]


def test_route_with_nothing_loaded_gives_an_empty_list(use):
    load_old_quotes(use, [])

    assert client.get("/api/devis-anciens").json() == {"quotes": []}


def test_tables_not_loaded_give_503(use):
    response = client.get("/api/devis-anciens")

    assert response.status_code == 503
    assert response.json() == {"detail": "Base de données indisponible"}


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(old_quote_router, "get_engine", lambda: None)

    assert client.get("/api/devis-anciens").status_code == 503


def test_report_counts_anomalies_and_lists_them():
    lines = report([(QUOTE, check_old_quote(QUOTE, [], TRACKED))])

    assert lines[:3] == ["Devis lus : 1, lignes : 2", "Anomalies : 3", "  designation_hors_tarif : 2"]
    assert lines[-1] == "  devis_Martin_1 (D12) : pose_non_chiffree — « Pose incluse ? » sans montant"


def test_report_of_an_empty_folder():
    assert report([]) == ["Devis lus : 0, lignes : 0", "Anomalies : 0"]

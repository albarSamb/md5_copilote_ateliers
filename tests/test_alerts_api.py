"""Alerts route on the dashboard dataset (in-memory SQLite) and a fake graph."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.alert_queries import SqlAlertRepository
from app.db_load import load_invoices, load_old_quotes, load_planning, load_quotes
from app.domain.invoices import Invoice, InvoiceLine, ReadInvoice, check_invoice
from app.domain.old_quotes import OldQuote, OldQuoteLine, check_old_quote
from app.domain.planning import clean_planning
from app.domain.quotes import Tariff, clean_quotes
from app.ingest.quotes import QuoteWorkbook
from app.main import api, app
from app.routers import alertes as alert_router
from app.routers.alertes import get_agreement_repository, get_alert_repository
from app.routers.dashboard import get_today
from tests.test_dashboard import INSTALLS, QUOTES

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)
TODAY = date(2026, 12, 18)


class FakeCatalog:
    def __init__(self, agreements=None, error=None):
        self._agreements = agreements or []
        self._error = error

    def list_agreements(self):
        if self._error:
            raise self._error
        return self._agreements


AGREEMENTS = [
    {"supplier": "K-Line", "active": True, "discount_pct": 8.0, "end_date": date(2026, 12, 31)},
    {"supplier": "Millet", "active": False, "discount_pct": 0.0, "end_date": date(2026, 6, 30)},
    {"supplier": "Lointain", "active": True, "discount_pct": 5.0, "end_date": date(2027, 6, 30)},
]


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


@pytest.fixture
def use(engine):
    def _use(catalog, quotes=QUOTES, installs=INSTALLS):
        load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes(quotes, {})))
        load_planning(engine, clean_planning(installs, {}))
        api.dependency_overrides[get_alert_repository] = lambda: SqlAlertRepository(engine)
        api.dependency_overrides[get_agreement_repository] = lambda: catalog
        api.dependency_overrides[get_today] = lambda: TODAY
    yield _use
    api.dependency_overrides.clear()


def _counts(body):
    return {group["rule"]: group["count"] for group in body["groups"]}


def test_alerts_are_grouped_by_rule_in_a_fixed_order(use):
    use(FakeCatalog(AGREEMENTS))

    response = client.get("/api/alertes")

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == "2026-12-18"
    assert body["unavailable_sources"] == []
    assert list(_counts(body).items()) == [
        ("accord_expire", 1), ("accord_bientot_expire", 1), ("devis_a_relancer", 3),
        ("tva_reduite_sans_rge", 0), ("pose_depassement", 2), ("pose_sans_heures_reelles", 1),
        ("prix_facture_au_dessus_tarif", 0), ("tva_reduite_sans_attestation", 0),
        ("tva_reduite_client_non_particulier", 0),
    ]
    assert body["total"] == 8
    groups = {group["rule"]: group for group in body["groups"]}
    # D2026-010 is open but has no date: not listed.
    assert [a["ref"] for a in groups["devis_a_relancer"]["alerts"]] == ["D2026-004", "D2026-005", "D2026-006"]
    first = groups["devis_a_relancer"]["alerts"][0]
    assert first["facts"] == {"client": "Mme Dumas", "date": "2026-02-20", "age_days": 301, "status": "envoye",
                              "reminders": 0, "amount_ht": 3000.0}
    assert "3 000 € HT" in first["message"]
    assert [a["ref"] for a in groups["pose_depassement"]["alerts"]] == ["ligne 3", "ligne 5"]
    assert groups["pose_depassement"]["alerts"][0]["facts"]["overrun_pct"] == 50.0
    assert groups["accord_bientot_expire"]["alerts"][0]["facts"] == {"end_date": "2026-12-31", "days_left": 13}
    assert groups["accord_expire"]["label"] == "Accords fournisseurs expirés"


def test_graph_not_configured_keeps_the_other_alerts(use):
    use(None)

    body = client.get("/api/alertes").json()

    assert body["unavailable_sources"] == ["graphe"]
    assert "accord_expire" not in _counts(body)
    assert body["total"] == 6


def test_graph_error_keeps_the_other_alerts(use):
    use(FakeCatalog(error=ServiceUnavailable("down")))

    response = client.get("/api/alertes")

    assert response.status_code == 200
    assert response.json()["unavailable_sources"] == ["graphe"]


def test_empty_data_gives_no_alert(use):
    use(FakeCatalog([]), quotes=[], installs=[])

    body = client.get("/api/alertes").json()

    assert body["total"] == 0
    assert all(count == 0 for count in _counts(body).values())


def test_tables_not_loaded_give_503(engine):
    api.dependency_overrides[get_alert_repository] = lambda: SqlAlertRepository(engine)
    api.dependency_overrides[get_agreement_repository] = lambda: FakeCatalog(AGREEMENTS)
    try:
        response = client.get("/api/alertes")
    finally:
        api.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Base de données indisponible"}


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(alert_router, "get_engine", lambda: None)
    api.dependency_overrides[get_agreement_repository] = lambda: FakeCatalog(AGREEMENTS)
    try:
        assert client.get("/api/alertes").status_code == 503
    finally:
        api.dependency_overrides.clear()


def test_invoice_billed_above_tariff_gives_an_alert(use, engine):
    use(FakeCatalog([]), quotes=[], installs=[])
    tariff = Tariff(ref="VB-BOIS", designation="Volet battant bois", purchase_price_ht=Decimal("50.00"),
                    sale_price=None, sale_price_approx=False, supplier="KPRO", supplier_source=None,
                    update_source=None)
    invoice = Invoice(supplier="KPRO Menuiseries", number="FA0001", date=date(2026, 3, 2),
                      lines=(InvoiceLine("VB-BOIS", "Volet", Decimal("2"), Decimal("53.10")),),
                      total_ht=Decimal("106.20"), vat_rate=Decimal("20"), vat=Decimal("21.24"),
                      total_ttc=Decimal("127.44"))
    load_invoices(engine, [ReadInvoice("20260001", "vlm", invoice, check_invoice(invoice, [tariff]))], [])

    body = client.get("/api/alertes").json()

    group = {g["rule"]: g for g in body["groups"]}["prix_facture_au_dessus_tarif"]
    assert group["count"] == 1
    assert group["alerts"][0]["ref"] == "FA0001"
    assert group["alerts"][0]["message"] == (
        "Facture FA0001 (KPRO Menuiseries) du 02/03/2026 : "
        "ligne 1 VB-BOIS : 53,10 € HT pour un tarif de 50,00 € (+6,2 %).")
    assert group["alerts"][0]["facts"] == {"file": "20260001", "supplier": "KPRO Menuiseries", "date": "2026-03-02"}


def test_old_quotes_with_reduced_vat_give_alerts(use, engine):
    use(FakeCatalog([]), quotes=[], installs=[])
    line = (OldQuoteLine(Decimal("1"), "Porte", Decimal("1000.00")),)
    town_hall = OldQuote("devis_Ville_1", "D2026-050", "Mairie de Saint-Sylvain", "Saint-Sylvain", line, None,
                         None, Decimal("1000.00"), Decimal("10"), Decimal("100.00"), Decimal("1100.00"), False)
    private = OldQuote("devis_Martin_2", "D2026-051", "M. Martin", "Angers", line, None, None,
                       Decimal("1000.00"), Decimal("5.5"), Decimal("55.00"), Decimal("1055.00"), True)
    load_old_quotes(engine, [(q, check_old_quote(q, [], [])) for q in (town_hall, private)])

    body = client.get("/api/alertes").json()

    groups = {g["rule"]: g for g in body["groups"]}
    assert groups["tva_reduite_client_non_particulier"]["count"] == 1
    assert groups["tva_reduite_client_non_particulier"]["alerts"][0]["message"] == (
        "Ancien devis D2026-050 (Mairie de Saint-Sylvain, fichier « devis_Ville_1 ») : TVA 10 % pour "
        "Mairie de Saint-Sylvain : client non particulier, 20 % attendus sauf local d'habitation.")
    assert [a["ref"] for a in groups["tva_reduite_sans_attestation"]["alerts"]] == ["D2026-051"]
    assert groups["tva_reduite_sans_attestation"]["alerts"][0]["facts"] == {
        "file": "devis_Martin_2", "client": "M. Martin"}
    assert body["total"] == 2

"""Invoice loading, /api/factures, the comparison script and the load script (in-memory SQLite, no network)."""

import json
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from app.db_load import facture_anomalies, facture_lignes, factures_fournisseurs, load_invoices
from app.domain.invoices import FieldScore, Invoice, InvoiceLine, ReadInvoice, check_invoice
from app.domain.quotes import Tariff
from app.ingest.invoices import invoice_to_dict
from app.invoice_queries import SqlInvoiceRepository
from app.main import api, app
from app.routers import factures as invoice_router
from app.routers.factures import get_invoice_repository
from eval import compare_invoices
from scripts import load_invoices as load_script

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)

TARIFFS = [Tariff(ref="VB-BOIS", designation="Volet battant bois", purchase_price_ht=Decimal("50.00"),
                  sale_price=None, sale_price_approx=False, supplier="KPRO", supplier_source=None,
                  update_source=None)]
ABOVE = Invoice(supplier="KPRO Menuiseries", number="FA0001", date=date(2026, 3, 2),
                lines=(InvoiceLine("VB-BOIS", "Volet", Decimal("2"), Decimal("53.10")),
                       InvoiceLine("PORTE-XYZ", "Porte", Decimal("1"), Decimal("100.00"))),
                total_ht=Decimal("206.20"), vat_rate=Decimal("20"), vat=Decimal("41.24"),
                total_ttc=Decimal("247.44"), notes=("voir avoir",))
CLEAN = Invoice(supplier="KPRO Menuiseries", number="FA0002", date=date(2026, 1, 5),
                lines=(InvoiceLine("VB BOIS", "Volet", Decimal("1"), Decimal("50.00")),),
                total_ht=Decimal("50.00"), vat_rate=Decimal("20"), vat=Decimal("10.00"), total_ttc=Decimal("60.00"))
COMPARISON = [
    {"reader": "vlm", "family": "en-tête", "correct": 3, "fields": 3, "seconds": 12.5},
    {"reader": "vlm", "family": "quantités", "correct": 2, "fields": 2, "seconds": 12.5},
    {"reader": "ocr", "family": "en-tête", "correct": 3, "fields": 3, "seconds": 2.1},
    {"reader": "ocr", "family": "quantités", "correct": 0, "fields": 2, "seconds": 2.1},
]


def _read(file_id, invoice):
    return ReadInvoice(file_id, "vlm", invoice, check_invoice(invoice, TARIFFS))


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


@pytest.fixture
def loaded(engine):
    load_invoices(engine, [_read("20260001", ABOVE), _read("20260002", CLEAN)], COMPARISON)
    api.dependency_overrides[get_invoice_repository] = lambda: SqlInvoiceRepository(engine)
    yield engine
    api.dependency_overrides.clear()


# ---------- Loading ----------

def test_load_invoices_writes_every_table_and_is_idempotent(engine):
    invoices = [_read("20260001", ABOVE), _read("20260002", CLEAN)]

    first = load_invoices(engine, invoices, COMPARISON)
    second = load_invoices(engine, invoices, COMPARISON)

    assert first == second == {"facture_comparaison": 4, "factures_fournisseurs": 2, "facture_lignes": 3,
                               "facture_anomalies": 3}
    with engine.connect() as connection:
        assert connection.execute(select(func.count()).select_from(factures_fournisseurs)).scalar() == 2
        line = connection.execute(select(facture_lignes).where(facture_lignes.c.position == 1,
                                                               facture_lignes.c.fichier == "20260001")).one()
        assert (line.ref_tarif, line.prix_tarif, line.ecart_pct, line.total_ligne) == (
            "VB-BOIS", Decimal("50.00"), Decimal("6.2"), Decimal("106.20"))
        codes = connection.execute(select(facture_anomalies.c.code).order_by(facture_anomalies.c.rang)).scalars()
        assert list(codes) == ["prix_au_dessus_tarif", "reference_inconnue", "mention_avoir"]


def test_load_invoices_with_nothing_empties_the_tables(engine):
    load_invoices(engine, [_read("20260001", ABOVE)], COMPARISON)

    assert load_invoices(engine, [], []) == {"facture_comparaison": 0, "factures_fournisseurs": 0,
                                             "facture_lignes": 0, "facture_anomalies": 0}


# ---------- Route ----------

def test_invoices_route_lists_invoices_oldest_first_with_checks(loaded):
    response = client.get("/api/factures")

    assert response.status_code == 200
    body = response.json()
    assert [i["number"] for i in body["invoices"]] == ["FA0002", "FA0001"]
    above = body["invoices"][1]
    assert above["notes"] == ["voir avoir"]
    assert above["computed_total_ht"] == 206.2
    assert above["lines"][0] == {"position": 1, "ref": "VB-BOIS", "designation": "Volet", "quantity": 2.0,
                                 "unit_price_ht": 53.1, "line_total": 106.2, "tariff_ref": "VB-BOIS",
                                 "tariff_price": 50.0, "gap_pct": 6.2}
    assert above["lines"][1]["tariff_ref"] is None
    assert [a["code"] for a in above["anomalies"]] == ["prix_au_dessus_tarif", "reference_inconnue",
                                                       "mention_avoir"]
    assert body["invoices"][0]["anomalies"] == []


def test_invoices_route_gives_the_reader_comparison(loaded):
    comparison = client.get("/api/factures").json()["comparison"]

    assert [(r["reader"], r["correct"], r["fields"], r["mean_seconds"]) for r in comparison] == [
        ("vlm", 5, 5, 12.5), ("ocr", 3, 5, 2.1)]
    assert comparison[1]["families"][1] == {"family": "quantités", "correct": 0, "fields": 2}


def test_invoices_route_with_empty_tables(engine):
    load_invoices(engine, [], [])
    api.dependency_overrides[get_invoice_repository] = lambda: SqlInvoiceRepository(engine)
    try:
        body = client.get("/api/factures").json()
    finally:
        api.dependency_overrides.clear()

    assert body == {"invoices": [], "comparison": []}


def test_tables_not_loaded_give_503(engine):
    api.dependency_overrides[get_invoice_repository] = lambda: SqlInvoiceRepository(engine)
    try:
        response = client.get("/api/factures")
    finally:
        api.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Base de données indisponible"}


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(invoice_router, "get_engine", lambda: None)

    assert client.get("/api/factures").status_code == 503


# ---------- Comparison script ----------

def _scores(ok_flags, fields):
    return [FieldScore(field, None, None, ok) for field, ok in zip(fields, ok_flags, strict=True)]


def test_score_table_counts_by_reader_and_family():
    fields = ["fournisseur", "TVA", "mentions", "ligne 1 référence", "ligne 1 quantité", "ligne 1 prix unitaire"]
    results = {"1": {"vlm": _scores([True] * 6, fields), "ocr": _scores([True, False, True, True, False, True],
                                                                         fields)}}

    rows = compare_invoices.score_table(results)

    assert [(r["reader"], r["correct"], r["fields"]) for r in rows] == [("vlm", 6, 6), ("ocr", 4, 6)]
    assert {f["family"]: (f["correct"], f["fields"]) for f in rows[1]["families"]} == {
        "en-tête": (1, 1), "totaux": (0, 1), "mentions": (1, 1), "références": (1, 1), "quantités": (0, 1),
        "prix unitaires": (1, 1)}


def test_score_table_without_results_gives_zero_fields():
    rows = compare_invoices.score_table({})

    assert [(r["correct"], r["fields"]) for r in rows] == [(0, 0), (0, 0)]


def test_rescore_reads_saved_extractions_without_any_model(tmp_path, monkeypatch):
    def no_settings():
        raise AssertionError("no model call when rescoring")

    monkeypatch.setattr(compare_invoices, "get_settings", no_settings)
    truth = {"id": "20260001", **invoice_to_dict(ABOVE)}
    (tmp_path / "truth.json").write_text(json.dumps({"invoices": [truth]}), encoding="utf-8")
    ocr = invoice_to_dict(ABOVE) | {"vat": None}
    saved = {"date": "2026-12-18", "vlm_model": "fake-vlm", "errors": [], "mean_seconds": {"vlm": 10, "ocr": 2},
             "invoices": [{"file_id": "20260001", "vlm": invoice_to_dict(ABOVE), "ocr": ocr}]}
    (tmp_path / "factures_extraites.json").write_text(json.dumps(saved), encoding="utf-8")

    code = compare_invoices.main(["--rescore", "--truth", str(tmp_path / "truth.json"), "--output", str(tmp_path)])

    assert code == 0
    result = json.loads((tmp_path / "factures_comparaison.json").read_text(encoding="utf-8"))
    assert [(r["reader"], r["correct"], r["fields"]) for r in result["summary"]] == [("vlm", 13, 13),
                                                                                    ("ocr", 12, 13)]
    assert result["mean_seconds"] == {"vlm": 10, "ocr": 2}
    assert "| VLM | 13/13 |" in (tmp_path / "factures_comparaison.md").read_text(encoding="utf-8")


# ---------- Load script ----------

def test_load_script_dry_run_checks_without_writing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(load_script, "read_quote_workbook", lambda path: type("W", (), {"tariffs": TARIFFS}))
    monkeypatch.setattr(load_script, "get_engine", lambda: pytest.fail("dry run must not open the database"))
    extracted = {"invoices": [{"file_id": "20260001", "vlm": invoice_to_dict(ABOVE)},
                              {"file_id": "20260002", "ocr": invoice_to_dict(CLEAN)}]}
    comparison = {"summary": [{"reader": "vlm", "correct": 1, "fields": 1,
                               "families": [{"family": "en-tête", "correct": 1, "fields": 1}]}],
                  "mean_seconds": {"vlm": 3.0}}
    (tmp_path / "x.json").write_text(json.dumps(extracted), encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps(comparison), encoding="utf-8")

    code = load_script.main(["--dry-run", "--extracted", str(tmp_path / "x.json"),
                             "--comparison", str(tmp_path / "c.json")])

    assert code == 0
    out = capsys.readouterr().out
    assert "Factures : 1, lignes : 2" in out
    assert "prix_au_dessus_tarif : 1" in out
    assert load_script.comparison_rows(comparison) == [
        {"reader": "vlm", "family": "en-tête", "correct": 1, "fields": 1, "seconds": 3.0}]


def test_load_script_without_database_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(load_script, "read_quote_workbook", lambda path: type("W", (), {"tariffs": TARIFFS}))
    monkeypatch.setattr(load_script, "get_engine", lambda: None)
    (tmp_path / "x.json").write_text(json.dumps({"invoices": []}), encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps({"summary": []}), encoding="utf-8")

    assert load_script.main(["--extracted", str(tmp_path / "x.json"), "--comparison", str(tmp_path / "c.json")]) == 1

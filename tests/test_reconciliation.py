"""Reconciliation, accounting quality and install hours on a small fictive dataset checkable by hand."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.accounting_queries import SqlAccountingRepository
from app.dashboard_queries import SqlDashboardRepository
from app.db_load import load_accounting, load_planning, load_quotes
from app.domain.accounting import clean_entries
from app.domain.planning import clean_planning
from app.domain.quotes import clean_quotes
from app.ingest.quotes import QuoteWorkbook
from tests.test_accounting import _row
from tests.test_dashboard import INSTALLS, QUOTES

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

# By hand (signed quotes from test_dashboard: M. Arnaud 1000 + 1500, Mme Blanc 2000 "ok"):
#   invoiced  = 1000 (Blanc) + 2500.50 (Arnaud) + 700 (Zola) = 4200.50 ; line 5 excluded (sale at debit)
#   collected = line 9 only = 1200 ; lines 10 and 11 excluded
ENTRIES = [
    _row(3, "VE", "Fact Mme Blanc", credit="1000,00", piece="F2026-001"),
    _row(4, "VE", "Fact M. ARNAUD", credit="2500,50", piece="F2026-002"),
    _row(5, "VE", "Fact M. Arnaud", debit="300", piece="F2026-003"),
    _row(6, "VE", "Fact Mme Zola", credit="700", piece="F2026-004"),
    _row(7, "AC", "KPRO avoir", debit="400", piece="FA1"),
    _row(8, "AC", "KPRO fact", debit="900", piece="FA2"),
    _row(9, "BQ", "VIR CLIENT", debit="1200", piece="REL1"),
    _row(10, "BQ", "VIR CLIENT", credit="500", piece="REL2"),
    _row(11, "BQ", "VIR CLIENT ?", debit="800", piece="REL3"),
    _row(12, "BQ", "URSSAF", debit="300", piece="REL4"),
    _row(13, "BQ", "URSSAF", credit="300", piece="REL5"),
    _row(14, "BQ", "LOYER ATELIER", debit="200", credit="200", piece="REL6"),
    _row(15, "BQ", "FRAIS BANCAIRES", piece="REL7"),
    _row(16, "XX", "Journal inconnu", debit="10", piece="X1"),
    _row(17, "VE", "Fact M. Arnaud", credit="10", piece="F2026-005", entry_date="2026-03-01"),
]


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    yield engine
    engine.dispose()


@pytest.fixture
def loaded(engine):
    load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes(QUOTES, {})))
    load_planning(engine, clean_planning(INSTALLS, {}))
    load_accounting(engine, clean_entries(ENTRIES))
    return engine


@pytest.fixture
def empty(engine):
    load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes([], {})))
    load_planning(engine, clean_planning([], {}))
    load_accounting(engine, clean_entries([]))
    return engine


# ---------- Reconciliation by client ----------


def test_reconciliation(loaded):
    report = SqlAccountingRepository(loaded).reconciliation()

    assert report["signed_ht"] == 4500.0
    assert report["invoiced"] == 4200.5
    assert report["invoices"] == 3
    assert report["collected"] == 1200.0
    assert report["collected_entries"] == 1
    assert report["clients"] == [
        {"client": "M. Arnaud", "signed_ht": 2500.0, "invoiced": 2500.5, "invoices": 1, "gap": 0.5},
        {"client": "Mme Blanc", "signed_ht": 2000.0, "invoiced": 1000.0, "invoices": 1, "gap": -1000.0},
        {"client": "Mme Zola", "signed_ht": 0.0, "invoiced": 700.0, "invoices": 1, "gap": 700.0},
    ]


def test_reconciliation_on_an_empty_database(empty):
    assert SqlAccountingRepository(empty).reconciliation() == {
        "signed_ht": 0.0,
        "invoiced": 0.0,
        "invoices": 0,
        "collected": 0.0,
        "collected_entries": 0,
        "clients": [],
    }


# ---------- Accounting quality ----------


def test_quality_lists_every_inconsistent_entry(loaded):
    report = SqlAccountingRepository(loaded).quality()

    assert report["entries"] == 13
    assert report["entries_with_anomaly"] == 7
    assert {item["code"]: [e["line"] for e in item["entries"]] for item in report["anomalies"]} == {
        "avoir_au_debit": [7],
        "debit_et_credit": [14],
        "libelle_incertain": [11],
        "montant_absent": [15],
        "sens_douteux": [5, 10, 12],
    }
    assert {item["code"]: item["count"] for item in report["anomalies"]}["sens_douteux"] == 3
    first = report["anomalies"][0]["entries"][0]
    assert first == {"line": 7, "journal": "AC", "piece_ref": "FA1", "label": "KPRO avoir", "debit": 400.0,
                     "credit": None}
    assert [r["line"] for r in report["rejected"]] == [16, 17]
    assert all(r["reason"] for r in report["rejected"])


def test_quality_on_an_empty_database(empty):
    assert SqlAccountingRepository(empty).quality() == {
        "entries": 0, "entries_with_anomaly": 0, "anomalies": [], "rejected": []
    }


# ---------- Install hours ----------
# INSTALLS from test_dashboard: planned 8 / 16 / 6, actual 12 / none / 8.


def test_install_hours(loaded):
    assert SqlDashboardRepository(loaded).install_hours() == {
        "installs": 3,
        "planned_hours": 30.0,
        "with_actual": 2,
        "missing_actual": 1,
        "planned_hours_with_actual": 14.0,
        "actual_hours": 20.0,
        "gap_hours": 6.0,
        "overruns": 2,
        "overrun_hours": 6.0,
    }


def test_install_hours_on_an_empty_database(empty):
    assert SqlDashboardRepository(empty).install_hours() == {
        "installs": 0,
        "planned_hours": 0.0,
        "with_actual": 0,
        "missing_actual": 0,
        "planned_hours_with_actual": 0.0,
        "actual_hours": 0.0,
        "gap_hours": 0.0,
        "overruns": 0,
        "overrun_hours": 0.0,
    }

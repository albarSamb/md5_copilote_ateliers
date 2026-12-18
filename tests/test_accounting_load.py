"""Accounting export reading, SQL loading and load script (fictive export, in-memory SQLite)."""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from app.db_load import ecriture_anomalies, ecritures, ecritures_rejetees, load_accounting
from app.ingest.accounting import read_accounting
from scripts import load_accounting as script

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

EXPORT = "\n".join([
    "# DONNÉES FICTIVES · exercice pédagogique",
    "JournalCode;EcritureDate;CompteNum;CompteLib;PieceRef;EcritureLib;Debit;Credit",
    "VE;20261022;706000;Prestations de services;F2026-001;Fact Mme Pasquier;;7525,08",
    "AC;20260623;607000;Achats marchandises;FA2284;Point P avoir;3503,91;",
    "BQ;20261125;512000;Banque;REL5;VIR CLIENT;2518,08;",
    "BQ;20260228;512000;Banque;REL9;VIR CLIENT;896,36;896,36",
    "BQ;2026-11-14;512000;Banque;REL33;FRAIS BANCAIRES;;",
]).encode("latin-1")


@pytest.fixture
def export_path(tmp_path):
    path = tmp_path / "export.csv"
    path.write_bytes(EXPORT)
    return path


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    yield engine
    engine.dispose()


def _count(engine, table):
    with engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(table)).scalar_one()


def test_read_accounting_from_a_latin1_file(export_path):
    accounting = read_accounting(export_path)

    assert accounting.rows_read == 5
    assert [e.line for e in accounting.entries] == [3, 4, 5, 6]
    assert accounting.entries[0].client.name == "Mme Pasquier"
    assert [r.line for r in accounting.rejected] == [7]


def test_read_accounting_rejects_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_accounting(tmp_path / "absent.csv")


def test_load_accounting_writes_entries_anomalies_and_rejected_lines(engine, export_path):
    counts = load_accounting(engine, read_accounting(export_path))

    assert counts == {"ecritures_rejetees": 1, "ecritures": 4, "ecriture_anomalies": 2}
    with engine.connect() as connection:
        sale = connection.execute(select(ecritures).where(ecritures.c.ligne == 3)).mappings().one()
    assert sale["client_cle"] == "mme pasquier"
    assert float(sale["credit"]) == 7525.08


def test_load_accounting_twice_gives_the_same_database(engine, export_path):
    accounting = read_accounting(export_path)

    assert load_accounting(engine, accounting) == load_accounting(engine, accounting)
    assert _count(engine, ecritures) == 4
    assert _count(engine, ecriture_anomalies) == 2
    assert _count(engine, ecritures_rejetees) == 1


def test_script_dry_run_prints_the_report_without_touching_the_database(export_path, monkeypatch, capsys):
    monkeypatch.setattr(script, "get_engine", lambda: pytest.fail("dry run must not open the database"))

    assert script.main(["--dry-run", "--path", str(export_path)]) == 0

    output = capsys.readouterr().out
    assert "Lignes lues : 5" in output
    assert "Écritures retenues : 4 (AC 1, BQ 2, VE 1)" in output
    assert "rejetée ligne 7" in output
    assert "avoir_au_debit : 1" in output
    assert "debit_et_credit : 1" in output
    assert "Ventes sans anomalie : 1, 7525.08 €" in output


def test_script_writes_into_the_configured_database(export_path, monkeypatch, capsys, engine):
    monkeypatch.setattr(script, "get_engine", lambda: engine)

    assert script.main(["--path", str(export_path)]) == 0

    assert "'ecritures': 4" in capsys.readouterr().out


def test_script_without_database_url_fails(export_path, monkeypatch, capsys):
    monkeypatch.setattr(script, "get_engine", lambda: None)

    assert script.main(["--path", str(export_path)]) == 1
    assert "DATABASE_URL absent" in capsys.readouterr().err

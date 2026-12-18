from datetime import date
from decimal import Decimal

import pytest

from app.domain.accounting import clean_entries, parse_entry_date, rows_from_export

HEADER = "JournalCode;EcritureDate;CompteNum;CompteLib;PieceRef;EcritureLib;Debit;Credit"

# ---------- Export decoding ----------


def test_rows_from_export_decodes_latin1_skips_the_banner_and_numbers_lines():
    text = "\n".join([
        "# DONNÉES FICTIVES · exercice",
        HEADER,
        "VE;20261022;706000;Prestations de services;F2026-001;Fact Mme Pasquier;;7525,08",
        "",
        "BQ;20261125;512000;Banque;REL5;VIR CLIENT;2518,08;",
    ])

    rows = rows_from_export(text.encode("latin-1"))

    assert [row["ligne"] for row in rows] == [3, 5]
    assert rows[0]["EcritureLib"] == "Fact Mme Pasquier"
    assert rows[0]["Credit"] == "7525,08"
    assert rows[1]["Debit"] == "2518,08"


def test_rows_from_export_rejects_missing_columns():
    data = "JournalCode;EcritureDate;Debit\nVE;20261022;12\n".encode("latin-1")

    with pytest.raises(ValueError):
        rows_from_export(data)


def test_rows_from_export_of_an_empty_file():
    assert rows_from_export(b"") == []


# ---------- Values ----------


@pytest.mark.parametrize(("raw", "expected"), [("20261022", date(2026, 10, 22)), ("20260204", date(2026, 2, 4))])
def test_parse_entry_date(raw, expected):
    assert parse_entry_date(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "2026-10-22", "20261322", "2026102", "22102026x"])
def test_parse_entry_date_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_entry_date(raw)


# ---------- Entries and anomalies ----------


def _row(line, journal, label, debit="", credit="", piece="P1", entry_date="20260315"):
    account = {"VE": "706000", "AC": "607000", "BQ": "512000"}.get(journal, "000000")
    return {
        "ligne": line,
        "JournalCode": journal,
        "EcritureDate": entry_date,
        "CompteNum": account,
        "CompteLib": "Libellé compte",
        "PieceRef": piece,
        "EcritureLib": label,
        "Debit": debit,
        "Credit": credit,
    }


def test_clean_entries_reads_a_sale_with_its_client():
    result = clean_entries([_row(3, "VE", "Fact Copro. Résidence du Lac", credit="4352,77", piece="F2026-022")])

    entry = result.entries[0]
    assert entry.line == 3
    assert entry.journal == "VE"
    assert entry.entry_date == date(2026, 3, 15)
    assert entry.account == "706000"
    assert entry.piece_ref == "F2026-022"
    assert entry.debit is None
    assert entry.credit == Decimal("4352.77")
    assert entry.client.name == "Copro. Résidence du Lac"
    assert entry.client.key == "copro residence du lac"
    assert entry.anomalies == ()


@pytest.mark.parametrize(
    ("row", "anomalies"),
    [
        (_row(3, "AC", "KPRO fact", debit="900"), ()),
        (_row(3, "AC", "Point P avoir", debit="400"), ("avoir_au_debit",)),
        (_row(3, "BQ", "VIR CLIENT", debit="1200"), ()),
        (_row(3, "BQ", "VIR CLIENT", credit="500"), ("sens_douteux",)),
        (_row(3, "BQ", "VIR CLIENT ?", debit="800"), ("libelle_incertain",)),
        (_row(3, "BQ", "URSSAF", debit="300"), ("sens_douteux",)),
        (_row(3, "BQ", "URSSAF", credit="300"), ()),
        (_row(3, "BQ", "LOYER ATELIER", debit="225,23"), ("sens_douteux",)),
        (_row(3, "BQ", "CB CARBURANT", debit="60"), ("sens_douteux",)),
        (_row(3, "BQ", "FRAIS BANCAIRES", credit="12"), ()),
        (_row(3, "BQ", "LOYER ATELIER", debit="200", credit="200"), ("debit_et_credit",)),
        (_row(3, "BQ", "FRAIS BANCAIRES"), ("montant_absent",)),
        (_row(3, "VE", "Fact M. Arnaud", debit="300"), ("sens_douteux",)),
        (_row(3, "VE", "Prestation diverse", credit="300"), ("client_inconnu",)),
    ],
)
def test_clean_entries_flags_inconsistent_entries(row, anomalies):
    result = clean_entries([row])

    assert result.rejected == ()
    assert result.entries[0].anomalies == anomalies


def test_only_sales_carry_a_client():
    result = clean_entries([_row(3, "BQ", "VIR CLIENT", debit="1200")])

    assert result.entries[0].client is None


@pytest.mark.parametrize(
    "row",
    [
        _row(4, "XX", "Inconnu", debit="10"),
        _row(4, "VE", "Fact M. Arnaud", credit="12", entry_date="2026-03-01"),
        _row(4, "VE", "Fact M. Arnaud", credit="douze"),
    ],
)
def test_clean_entries_rejects_unreadable_entries_without_stopping(row):
    result = clean_entries([_row(3, "AC", "KPRO fact", debit="900"), row, _row(5, "AC", "KPRO fact", debit="100")])

    assert [entry.line for entry in result.entries] == [3, 5]
    assert len(result.rejected) == 1
    assert result.rejected[0].line == 4
    assert result.rejected[0].reason
    assert result.rows_read == 3


def test_clean_entries_empty():
    result = clean_entries([])

    assert result.entries == ()
    assert result.rejected == ()
    assert result.rows_read == 0

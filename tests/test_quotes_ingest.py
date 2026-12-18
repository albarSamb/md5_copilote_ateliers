from datetime import date
from decimal import Decimal

import pytest

from app.ingest import quotes as ingest
from app.ingest.quotes import clean_workbook, read_quote_workbook
from tests.fake_workbooks import QUOTE_ROWS, TARIFF_ROWS, write_quote_workbook


@pytest.fixture
def quote_workbook_path(tmp_path):
    return write_quote_workbook(tmp_path / "suivi.xlsx", QUOTE_ROWS, TARIFF_ROWS)


def test_read_quote_workbook_cleans_rows_with_their_excel_row(quote_workbook_path):
    workbook = read_quote_workbook(quote_workbook_path)

    cleaning = workbook.cleaning
    assert cleaning.rows_read == 3
    assert [q.number for q in cleaning.quotes] == ["D2026-001", "D2026-002"]
    assert [q.excel_row for q in cleaning.quotes] == [3, 5]
    assert [(d.excel_row, d.number) for d in cleaning.dropped] == [(6, "D2026-002")]
    assert cleaning.rejected == ()

    second = cleaning.quotes[1]
    assert second.quote_date == date(2026, 3, 3)
    assert second.amount_ht == Decimal("1300")
    assert [(line.designation, line.tariff_ref) for line in second.lines] == [
        ("Fenêtre PVC 2 vantaux", "FEN-PVC-2V"),
        ("Store banne", None),
    ]
    assert set(second.anomalies) == {"date_sans_annee", "tva_inconnue", "statut_interprete", "article_inconnu"}
    assert [t.ref for t in workbook.tariffs] == ["FEN-PVC-2V"]


def test_read_quote_workbook_never_reads_the_notes_sheet(quote_workbook_path, monkeypatch):
    sheets_read = []
    real_read_sheet = ingest.read_sheet

    def spy(path, sheet, **kwargs):
        sheets_read.append(sheet)
        return real_read_sheet(path, sheet, **kwargs)

    monkeypatch.setattr(ingest, "read_sheet", spy)
    read_quote_workbook(quote_workbook_path)

    assert sorted(sheets_read) == ["suivi devis 2026 (vrai)", "tarifs perso"]


def test_read_quote_workbook_with_empty_sheets(tmp_path):
    path = write_quote_workbook(tmp_path / "vide.xlsx", [], [])

    workbook = read_quote_workbook(path)

    assert workbook.tariffs == ()
    assert workbook.cleaning.quotes == ()
    assert workbook.cleaning.rows_read == 0


def test_read_quote_workbook_rejects_a_workbook_without_the_quote_sheet(tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "autre.xlsx"
    Workbook().save(path)

    with pytest.raises(ValueError):
        read_quote_workbook(path)


def test_clean_workbook_rejects_duplicate_tariff_refs():
    tariff_rows = [dict(zip(["réf", "désignation", "prix achat HT", "prix vente", "fournisseur", "MAJ"], row))
                   for row in TARIFF_ROWS * 2]

    with pytest.raises(ValueError):
        clean_workbook([], tariff_rows)

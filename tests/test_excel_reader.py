from openpyxl import Workbook
import pytest

from app.ingest.excel import read_sheet


@pytest.fixture
def workbook_path(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Grille"
    sheet.append(["Ref_Produit", "Prix_Achat_HT", None])
    sheet.append(["A-01", "420,00 €", None])
    sheet.append([None, "  ", None])
    sheet.append(["A-02", "290,00 €", "ignored: no header"])
    path = tmp_path / "ref.xlsx"
    workbook.save(path)
    return path


def test_read_sheet_returns_rows_keyed_by_header_and_skips_blank_rows(workbook_path):
    rows = read_sheet(workbook_path, "Grille")

    assert rows == [
        {"Ref_Produit": "A-01", "Prix_Achat_HT": "420,00 €"},
        {"Ref_Produit": "A-02", "Prix_Achat_HT": "290,00 €"},
    ]


def test_read_sheet_reads_a_lower_header_row_and_numbers_rows(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Suivi"
    sheet.append(["Bandeau", None])
    sheet.append(["N°", "montant"])
    sheet.append(["D1", 100])
    sheet.append([None, None])
    sheet.append(["D2", 200])
    path = tmp_path / "suivi.xlsx"
    workbook.save(path)

    rows = read_sheet(path, "Suivi", header_row=2, row_number_key="ligne_excel")

    assert rows == [
        {"ligne_excel": 3, "N°": "D1", "montant": 100},
        {"ligne_excel": 5, "N°": "D2", "montant": 200},
    ]


def test_read_sheet_rejects_invalid_header_row(workbook_path):
    with pytest.raises(ValueError):
        read_sheet(workbook_path, "Grille", header_row=0)


def test_read_sheet_rejects_row_number_key_clashing_with_a_column(workbook_path):
    with pytest.raises(ValueError):
        read_sheet(workbook_path, "Grille", row_number_key="Ref_Produit")


def test_read_sheet_rejects_unknown_sheet(workbook_path):
    with pytest.raises(ValueError):
        read_sheet(workbook_path, "Absente")


def test_read_sheet_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_sheet(tmp_path / "absent.xlsx", "Grille")

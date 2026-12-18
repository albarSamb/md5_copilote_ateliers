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


def test_read_sheet_rejects_unknown_sheet(workbook_path):
    with pytest.raises(ValueError):
        read_sheet(workbook_path, "Absente")


def test_read_sheet_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_sheet(tmp_path / "absent.xlsx", "Grille")

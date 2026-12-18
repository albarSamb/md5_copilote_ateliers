"""Read Bruno's quote-tracking workbook and clean it.

Only two sheets are read. The third one ("Feuil3") holds personal notes, including a supplier
portal code: it is never opened.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.domain.quotes import CleaningResult, Tariff, clean_quotes, tariff_from_row
from app.ingest.excel import read_sheet

QUOTE_SHEET = "suivi devis 2026 (vrai)"
TARIFF_SHEET = "tarifs perso"
# Row 1 is a banner ("DONNÉES FICTIVES …"); the column names are on row 2.
HEADER_ROW = 2
ROW_NUMBER_KEY = "ligne_excel"


@dataclass(frozen=True)
class QuoteWorkbook:
    tariffs: tuple[Tariff, ...]
    cleaning: CleaningResult


def read_quote_rows(path: Path) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Return (quote rows, tariff rows), each row carrying its Excel row number."""
    quotes = read_sheet(path, QUOTE_SHEET, header_row=HEADER_ROW, row_number_key=ROW_NUMBER_KEY)
    tariffs = read_sheet(path, TARIFF_SHEET, header_row=HEADER_ROW, row_number_key=ROW_NUMBER_KEY)
    return quotes, tariffs


def clean_workbook(
    quote_rows: Sequence[dict[str, object]], tariff_rows: Sequence[dict[str, object]]
) -> QuoteWorkbook:
    tariffs = tuple(tariff_from_row(row) for row in tariff_rows)
    refs = [tariff.ref for tariff in tariffs]
    if len(set(refs)) != len(refs):
        raise ValueError("Référence de tarif en double dans « tarifs perso »")
    tariff_refs = {tariff.designation: tariff.ref for tariff in tariffs if tariff.designation}
    return QuoteWorkbook(tariffs=tariffs, cleaning=clean_quotes(quote_rows, tariff_refs))


def read_quote_workbook(path: Path) -> QuoteWorkbook:
    return clean_workbook(*read_quote_rows(path))

"""Read Bruno's installation planning workbook and clean it."""

from pathlib import Path

from app.domain.planning import PlanningResult, clean_planning
from app.domain.quotes import Tariff
from app.ingest.excel import read_sheet

PLANNING_SHEET = "planning poses"
# Row 1 is a banner ("DONNÉES FICTIVES …"); the column names are on row 2.
HEADER_ROW = 2
ROW_NUMBER_KEY = "ligne_excel"


def read_planning(path: Path, tariffs: tuple[Tariff, ...]) -> PlanningResult:
    """Clean the planning; works are linked to Bruno's personal tariffs by their designation."""
    rows = read_sheet(path, PLANNING_SHEET, header_row=HEADER_ROW, row_number_key=ROW_NUMBER_KEY)
    tariff_refs = {tariff.designation: tariff.ref for tariff in tariffs if tariff.designation}
    return clean_planning(rows, tariff_refs)

"""Read an Excel sheet as a list of dicts keyed by the header row."""

from pathlib import Path

MAX_WORKBOOK_BYTES = 10 * 1024 * 1024


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_sheet(
    path: Path, sheet: str, header_row: int = 1, row_number_key: str | None = None
) -> list[dict[str, object]]:
    """Rows below ``header_row``; with ``row_number_key``, each row also carries its Excel row number."""
    # Imported here: openpyxl is a dev dependency, absent from the deployed app.
    from openpyxl import load_workbook

    if header_row < 1:
        raise ValueError(f"header_row must be >= 1, got {header_row}")
    if not path.is_file():
        raise FileNotFoundError(f"Workbook not found: {path}")
    if path.stat().st_size > MAX_WORKBOOK_BYTES:
        raise ValueError(f"Workbook too large (> {MAX_WORKBOOK_BYTES} bytes): {path.name}")

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in workbook.sheetnames:
            raise ValueError(f"Sheet {sheet!r} not found in {path.name}")
        rows = workbook[sheet].iter_rows(min_row=header_row, values_only=True)
        header = next(rows, None)
        if header is None:
            return []
        keys = [None if _is_blank(name) else str(name).strip() for name in header]
        if row_number_key is not None and row_number_key in keys:
            raise ValueError(f"Column {row_number_key!r} clashes with the row number key")
        result = []
        for row_number, values in enumerate(rows, start=header_row + 1):
            if all(_is_blank(value) for value in values):
                continue
            row = {key: value for key, value in zip(keys, values) if key is not None}
            if row_number_key is not None:
                row = {row_number_key: row_number, **row}
            result.append(row)
        return result
    finally:
        workbook.close()

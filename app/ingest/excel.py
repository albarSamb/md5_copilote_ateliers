"""Read an Excel sheet as a list of dicts keyed by the header row."""

from pathlib import Path

MAX_WORKBOOK_BYTES = 10 * 1024 * 1024


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_sheet(path: Path, sheet: str) -> list[dict[str, object]]:
    # Imported here: openpyxl is a dev dependency, absent from the deployed app.
    from openpyxl import load_workbook

    if not path.is_file():
        raise FileNotFoundError(f"Workbook not found: {path}")
    if path.stat().st_size > MAX_WORKBOOK_BYTES:
        raise ValueError(f"Workbook too large (> {MAX_WORKBOOK_BYTES} bytes): {path.name}")

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in workbook.sheetnames:
            raise ValueError(f"Sheet {sheet!r} not found in {path.name}")
        rows = workbook[sheet].iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            return []
        keys = [None if _is_blank(name) else str(name).strip() for name in header]
        return [
            {key: value for key, value in zip(keys, values) if key is not None}
            for values in rows
            if not all(_is_blank(value) for value in values)
        ]
    finally:
        workbook.close()

"""Read the accountant's export file and clean it."""

from pathlib import Path

from app.domain.accounting import AccountingResult, clean_entries, rows_from_export

MAX_EXPORT_BYTES = 5 * 1024 * 1024


def read_accounting(path: Path) -> AccountingResult:
    if not path.is_file():
        raise FileNotFoundError(f"Export not found: {path}")
    if path.stat().st_size > MAX_EXPORT_BYTES:
        raise ValueError(f"Export too large (> {MAX_EXPORT_BYTES} bytes): {path.name}")
    return clean_entries(rows_from_export(path.read_bytes()))

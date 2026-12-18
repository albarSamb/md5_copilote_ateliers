"""Supplier agreement validity."""

from datetime import date, datetime

from app.domain.catalog import Agreement


def agreement_in_force(agreement: Agreement, day: date) -> bool:
    """True if the agreement is flagged active and its end date (included) is not passed."""
    if not isinstance(day, date) or isinstance(day, datetime):
        raise TypeError(f"Expected a date, got {type(day).__name__}")
    return agreement.active and day <= agreement.end_date

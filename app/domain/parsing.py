"""Parse French-formatted spreadsheet values ("1 470,00 €", "2,5 h", "5,5%")."""

import re
from datetime import date, datetime
from decimal import Decimal

_SPACES = re.compile(r"[\s  ]+")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")
_YES_NO = {"oui": True, "non": False}


def _clean_text(raw: object) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def parse_number(raw: object) -> Decimal | None:
    """Return a Decimal, None for an empty cell, or raise ValueError."""
    if isinstance(raw, bool):
        raise ValueError(f"Unreadable number: {raw!r}")
    if isinstance(raw, (int, float, Decimal)):
        # str() first, so that 1.5 does not become 1.5000000000000000277...
        return Decimal(str(raw))
    text = _clean_text(raw)
    if text is None:
        return None
    compact = _SPACES.sub("", text)
    if not _NUMBER.fullmatch(compact):
        raise ValueError(f"Unreadable number: {raw!r}")
    return Decimal(compact.replace(",", "."))


def _parse_with_unit(raw: object, unit: str) -> Decimal | None:
    text = _clean_text(raw) if isinstance(raw, str) else raw
    if isinstance(text, str) and text.endswith(unit):
        text = text[: -len(unit)]
    return parse_number(text)


def parse_amount(raw: object) -> Decimal | None:
    return _parse_with_unit(raw, "€")


def parse_hours(raw: object) -> Decimal | None:
    return _parse_with_unit(raw, "h")


def parse_percent(raw: object) -> Decimal | None:
    return _parse_with_unit(raw, "%")


def parse_yes_no(raw: object) -> bool:
    text = _clean_text(raw)
    if text is None or text.lower() not in _YES_NO:
        raise ValueError(f"Expected Oui/Non, got {raw!r}")
    return _YES_NO[text.lower()]


def parse_date(raw: object) -> date:
    # datetime is a subclass of date: test it first.
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = _clean_text(raw)
    if text is None:
        raise ValueError("Missing date")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Expected an ISO date (YYYY-MM-DD), got {raw!r}") from exc

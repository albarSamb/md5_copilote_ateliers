"""Specification of French-formatted value parsing (spreadsheet cells)."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from app.domain.parsing import (
    parse_amount,
    parse_date,
    parse_hours,
    parse_number,
    parse_percent,
    parse_yes_no,
)

NBSP = " "
NARROW_NBSP = " "


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,45", Decimal("1.45")),
        ("1 470,00", Decimal("1470.00")),
        (f"1{NBSP}470,00", Decimal("1470.00")),
        (f"1{NARROW_NBSP}470,00", Decimal("1470.00")),
        ("1.30", Decimal("1.30")),
        (" 0,22 ", Decimal("0.22")),
        (8, Decimal("8")),
        (1.5, Decimal("1.5")),
    ],
)
def test_parse_number_reads_french_formats(raw, expected):
    assert parse_number(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_parse_number_returns_none_for_empty(raw):
    assert parse_number(raw) is None


@pytest.mark.parametrize("raw", ["abc", "1,2,3", "12abc", "~2150"])
def test_parse_number_rejects_garbage(raw):
    with pytest.raises(ValueError):
        parse_number(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 470,00 €", Decimal("1470.00")),
        ("609,00 €", Decimal("609.00")),
        ("420 €", Decimal("420")),
    ],
)
def test_parse_amount_strips_euro_sign(raw, expected):
    assert parse_amount(raw) == expected


def test_parse_amount_rejects_other_unit():
    with pytest.raises(ValueError):
        parse_amount("2,5 h")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("2,5 h", Decimal("2.5")), ("4,0 h", Decimal("4.0")), ("7h", Decimal("7"))],
)
def test_parse_hours_strips_unit(raw, expected):
    assert parse_hours(raw) == expected


def test_parse_hours_rejects_other_unit():
    with pytest.raises(ValueError):
        parse_hours("55,00 €")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("5,5%", Decimal("5.5")), ("25,0 %", Decimal("25.0")), ("8", Decimal("8"))],
)
def test_parse_percent_strips_sign(raw, expected):
    assert parse_percent(raw) == expected


def test_parse_percent_rejects_other_unit():
    with pytest.raises(ValueError):
        parse_percent("5,5 €")


@pytest.mark.parametrize("parser", [parse_amount, parse_hours, parse_percent])
def test_unit_parsers_return_none_for_empty(parser):
    assert parser(None) is None
    assert parser("  ") is None


@pytest.mark.parametrize(("raw", "expected"), [("Oui", True), ("non", False), (" OUI ", True)])
def test_parse_yes_no(raw, expected):
    assert parse_yes_no(raw) is expected


@pytest.mark.parametrize("raw", [None, "", "peut-être"])
def test_parse_yes_no_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_yes_no(raw)


@pytest.mark.parametrize(
    "raw",
    ["2026-12-31", datetime(2026, 12, 31, 0, 0), date(2026, 12, 31)],
)
def test_parse_date_accepts_iso_and_excel_values(raw):
    assert parse_date(raw) == date(2026, 12, 31)


@pytest.mark.parametrize("raw", [None, "", "31/12/2026", "2026-13-01"])
def test_parse_date_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_date(raw)

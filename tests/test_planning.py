from datetime import date
from decimal import Decimal

import pytest

from app.domain.planning import (
    PLANNING_YEAR,
    clean_planning,
    install_date,
    parse_team,
    parse_week,
    parse_weekday,
)

# ---------- Value parsers ----------


def test_planning_year_is_2026():
    assert PLANNING_YEAR == 2026


@pytest.mark.parametrize(("raw", "expected"), [("S2", 2), ("s12", 12), (" S 49 ", 49), ("S53", 53)])
def test_parse_week(raw, expected):
    assert parse_week(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "2", "S0", "S54", "Semaine 2", "S2b", 12])
def test_parse_week_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_week(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("lun", 1), ("lundi", 1), ("Lundi", 1), ("mar", 2), ("Mardi", 2), ("mer", 3), ("jeu", 4),
     ("ven", 5), (" vendredi ", 5), ("sam", 6)],
)
def test_parse_weekday_returns_the_iso_day(raw, expected):
    assert parse_weekday(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "lu", "x", "lundo", "fin de semaine", 3])
def test_parse_weekday_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_weekday(raw)


@pytest.mark.parametrize(
    ("week", "weekday", "expected"),
    [(2, 1, date(2026, 1, 5)), (2, 3, date(2026, 1, 7)), (49, 5, date(2026, 12, 4)), (53, 1, date(2026, 12, 28))],
)
def test_install_date_uses_iso_weeks_of_2026(week, weekday, expected):
    assert install_date(week, weekday) == expected


def test_install_date_rejects_impossible_week():
    with pytest.raises(ValueError):
        install_date(54, 1)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("Kevin + Théo", ("Kevin", "Théo")), ("Bruno", ("Bruno",)), ("intérim", ("intérim",)),
     ("Kevin+Théo", ("Kevin", "Théo"))],
)
def test_parse_team(raw, expected):
    assert parse_team(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "  ", " + "])
def test_parse_team_rejects_empty(raw):
    with pytest.raises(ValueError):
        parse_team(raw)


# ---------- Whole sheet ----------

TARIFF_REFS = {"Porte d'entrée alu": "PE-ALU", "Fenêtre PVC 2 vantaux": "FEN-PVC-2V"}


def _row(excel_row, **values):
    base = {
        "semaine": "S2",
        "jour": "lundi",
        "équipe": "Bruno",
        "client": "Mme Durand",
        "adresse": "Angers",
        "ouvrage": "Fenêtre PVC 2 vantaux",
        "heures prévues": 8,
        "heures réelles": 10,
        "note": "RAS",
    }
    base.update(values)
    return {"ligne_excel": excel_row, **base}


def test_clean_planning_builds_installs_with_dates_and_sources():
    rows = [
        _row(3, jour="mer", **{"équipe": "Kevin + Théo", "client": "MME DURAND", "ouvrage": "Porte d'entrée alu",
                               "heures réelles": None, "note": "client absent"}),
        _row(4, semaine="S3", jour="Mardi", ouvrage="Store banne"),
    ]

    result = clean_planning(rows, TARIFF_REFS)

    assert result.rows_read == 2
    assert result.rejected == ()
    first, second = result.installs
    assert first.excel_row == 3
    assert (first.week, first.weekday, first.install_date) == (2, 3, date(2026, 1, 7))
    assert first.day_source == "mer"
    assert first.team == ("Kevin", "Théo")
    assert first.team_source == "Kevin + Théo"
    assert first.client.name == "Mme Durand"
    assert first.client.key == "mme durand"
    assert first.city == "Angers"
    assert first.work == "Porte d'entrée alu"
    assert first.tariff_ref == "PE-ALU"
    assert first.planned_hours == Decimal("8")
    assert first.actual_hours is None
    assert first.note == "client absent"
    assert second.install_date == date(2026, 1, 13)
    assert second.tariff_ref is None
    assert second.actual_hours == Decimal("10")


@pytest.mark.parametrize(
    "bad",
    [{"semaine": "S99"}, {"jour": "?"}, {"client": None}, {"heures prévues": None}, {"heures prévues": "beaucoup"},
     {"équipe": ""}],
)
def test_clean_planning_rejects_unreadable_rows_without_stopping(bad):
    rows = [_row(3), _row(4, **bad), _row(5)]

    result = clean_planning(rows, TARIFF_REFS)

    assert [install.excel_row for install in result.installs] == [3, 5]
    assert len(result.rejected) == 1
    assert result.rejected[0].excel_row == 4
    assert result.rejected[0].reason


def test_clean_planning_empty_sheet():
    result = clean_planning([], TARIFF_REFS)

    assert result.installs == ()
    assert result.rejected == ()
    assert result.rows_read == 0

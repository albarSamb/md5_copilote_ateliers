"""Cleaning rules for Bruno's installation planning. Pure functions: no file, no database.

Assumptions (documented in docs/etapes/05-tableau-de-bord.md): "S2" is ISO week 2 of 2026 and the
day column is a day of that week.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.domain.parsing import parse_hours
from app.domain.quotes import Client, normalize_client
from app.domain.text import normalize

PLANNING_YEAR = 2026
MIN_DAY_ABBREVIATION = 3

_WEEK = re.compile(r"^S\s*(\d{1,2})$", re.IGNORECASE)
_DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def parse_week(raw: object) -> int:
    if not isinstance(raw, str):
        raise ValueError(f"Semaine illisible : {raw!r}")
    match = _WEEK.match(raw.strip())
    if not match:
        raise ValueError(f"Semaine illisible : {raw!r}")
    week = int(match.group(1))
    if not 1 <= week <= 53:
        raise ValueError(f"Semaine impossible : {raw!r}")
    return week


def parse_weekday(raw: object) -> int:
    """ISO day number (Monday = 1) from a full or abbreviated French day name."""
    if not isinstance(raw, str):
        raise ValueError(f"Jour illisible : {raw!r}")
    key = normalize(raw)
    if len(key) >= MIN_DAY_ABBREVIATION:
        for number, name in enumerate(_DAYS, start=1):
            if name.startswith(key):
                return number
    raise ValueError(f"Jour illisible : {raw!r}")


def install_date(week: int, weekday: int, year: int = PLANNING_YEAR) -> date:
    try:
        return date.fromisocalendar(year, week, weekday)
    except ValueError as exc:
        raise ValueError(f"Semaine {week} jour {weekday} impossible en {year}") from exc


def parse_team(raw: object) -> tuple[str, ...]:
    members = tuple(part.strip() for part in str(raw or "").split("+") if part.strip())
    if not members:
        raise ValueError(f"Équipe absente : {raw!r}")
    return members


@dataclass(frozen=True)
class Install:
    excel_row: int
    week: int
    weekday: int
    install_date: date
    day_source: str
    team: tuple[str, ...]
    team_source: str
    client: Client
    city: str | None
    work: str | None
    tariff_ref: str | None
    planned_hours: Decimal
    actual_hours: Decimal | None
    note: str | None


@dataclass(frozen=True)
class RejectedInstall:
    excel_row: int
    reason: str


@dataclass(frozen=True)
class PlanningResult:
    installs: tuple[Install, ...]
    rejected: tuple[RejectedInstall, ...]
    rows_read: int


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _install_from_row(row: Mapping[str, object], tariff_index: Mapping[str, str]) -> Install:
    week = parse_week(row.get("semaine"))
    weekday = parse_weekday(row.get("jour"))
    planned = parse_hours(row.get("heures prévues"))
    if planned is None:
        raise ValueError("Heures prévues absentes")
    work = _text(row.get("ouvrage"))
    return Install(
        excel_row=int(row["ligne_excel"]),
        week=week,
        weekday=weekday,
        install_date=install_date(week, weekday),
        day_source=str(row.get("jour")).strip(),
        team=parse_team(row.get("équipe")),
        team_source=str(row.get("équipe")).strip(),
        client=normalize_client(row.get("client")),
        city=_text(row.get("adresse")),
        work=work,
        tariff_ref=tariff_index.get(normalize(work)) if work else None,
        planned_hours=planned,
        actual_hours=parse_hours(row.get("heures réelles")),
        note=_text(row.get("note")),
    )


def clean_planning(rows: Sequence[Mapping[str, object]], tariff_refs: Mapping[str, str]) -> PlanningResult:
    tariff_index = {normalize(designation): ref for designation, ref in tariff_refs.items()}
    installs: list[Install] = []
    rejected: list[RejectedInstall] = []
    for row in rows:
        try:
            installs.append(_install_from_row(row, tariff_index))
        except ValueError as exc:
            rejected.append(RejectedInstall(int(row["ligne_excel"]), str(exc)))
    return PlanningResult(installs=tuple(installs), rejected=tuple(rejected), rows_read=len(rows))

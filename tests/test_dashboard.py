"""Dashboard aggregates on a small fictive dataset, small enough to check every figure by hand."""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.dashboard_queries import SqlDashboardRepository
from app.db_load import load_planning, load_quotes
from app.domain.planning import clean_planning
from app.domain.quotes import clean_quotes
from app.ingest.quotes import QuoteWorkbook

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")


def _quote(excel_row, number, quote_date, client, amount, status, remark=None):
    return {
        "ligne_excel": excel_row,
        "N°": number,
        "date": quote_date,
        "client": client,
        "ville": "Angers",
        "objet": "Fenêtre PVC 2 vantaux",
        "montant": amount,
        "TVA?": "10",
        "statut": status,
        "relance": None,
        "remarque": remark,
    }


# By hand:
#   signed  = D1 1000 + D2 2000 ("ok") + D9 1500      -> 3 quotes, 4500
#   lost    = D3 500                                    -> 1 quote, 500
#   open    = D4 3000 + D5 400 + D6 700 + D7 800 + D10 (no amount) -> 5 quotes, 4900
#   to qualify = D8 600                                 -> 1 quote, 600
#   rate (decided)    = 3 / (3 + 1) = 0.75
#   rate (with status) = 3 / 9 = 0.3333
QUOTES = [
    _quote(3, "D2026-001", "10/01/2026", "M. Arnaud", 1000, "signé"),
    _quote(4, "D2026-002", "15/01/2026", "Mme Blanc", 2000, "ok"),
    _quote(5, "D2026-003", "03/02/2026", "M. Colin", 500, "perdu"),
    _quote(6, "D2026-004", "20/02/2026", "Mme Dumas", 3000, "envoyé"),
    _quote(7, "D2026-005", "21/02/2026", "M. Etienne", 400, "relancé"),
    _quote(8, "D2026-006", "01/03/2026", "Mme Fabre", 700, "en attente"),
    _quote(9, "D2026-007", "02/03/2026", "M. Garnier", 800, "à refaire"),
    _quote(10, "D2026-008", "05/03/2026", "Mme Henry", 600, None),
    _quote(11, "D2026-009", "10/03/2026", "M. Arnaud", 1500, "signé", remark="doublon ?"),
    _quote(12, "D2026-010", None, "Mme Imbert", None, "envoyé"),
]


def _install(excel_row, week, day, team, client, planned, actual, work="Fenêtre PVC 2 vantaux"):
    return {
        "ligne_excel": excel_row,
        "semaine": week,
        "jour": day,
        "équipe": team,
        "client": client,
        "adresse": "Angers",
        "ouvrage": work,
        "heures prévues": planned,
        "heures réelles": actual,
        "note": None,
    }


INSTALLS = [
    _install(3, "S2", "mer", "Kevin + Théo", "Mme Blanc", 8, 12),
    _install(4, "S2", "lundi", "Bruno", "M. Arnaud", 16, None),
    _install(5, "S3", "lun", "Kevin", "Mme Dumas", 6, 8),
]


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    yield engine
    engine.dispose()


@pytest.fixture
def repository(engine):
    load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes(QUOTES, {})))
    load_planning(engine, clean_planning(INSTALLS, {}))
    return SqlDashboardRepository(engine)


@pytest.fixture
def empty_repository(engine):
    load_quotes(engine, QuoteWorkbook(tariffs=(), cleaning=clean_quotes([], {})))
    load_planning(engine, clean_planning([], {}))
    return SqlDashboardRepository(engine)


# ---------- Indicators ----------


def test_kpis(repository):
    assert repository.kpis() == {
        "quotes": 10,
        "signed": {"count": 3, "amount_ht": 4500.0},
        "lost": {"count": 1, "amount_ht": 500.0},
        "open": {"count": 5, "amount_ht": 4900.0},
        "to_qualify": {"count": 1, "amount_ht": 600.0},
        "signature_rate_decided": {"rate": 0.75, "signed": 3, "base": 4},
        "signature_rate_with_status": {"rate": 0.3333, "signed": 3, "base": 9},
        "suspected_duplicates": 1,
        "quotes_without_amount": 1,
    }


def test_kpis_on_an_empty_database(empty_repository):
    assert empty_repository.kpis() == {
        "quotes": 0,
        "signed": {"count": 0, "amount_ht": 0.0},
        "lost": {"count": 0, "amount_ht": 0.0},
        "open": {"count": 0, "amount_ht": 0.0},
        "to_qualify": {"count": 0, "amount_ht": 0.0},
        "signature_rate_decided": {"rate": None, "signed": 0, "base": 0},
        "signature_rate_with_status": {"rate": None, "signed": 0, "base": 0},
        "suspected_duplicates": 0,
        "quotes_without_amount": 0,
    }


# ---------- Monthly signed revenue ----------


def test_monthly_signed_revenue_lists_the_twelve_months(repository):
    report = repository.monthly(2026)

    assert report["year"] == 2026
    assert report["quotes_without_date"] == 1
    months = report["months"]
    assert [m["month"] for m in months] == list(range(1, 13))
    assert months[0] == {"month": 1, "label": "2026-01", "quotes": 2, "signed": 2, "signed_amount_ht": 3000.0}
    assert months[1] == {"month": 2, "label": "2026-02", "quotes": 3, "signed": 0, "signed_amount_ht": 0.0}
    assert months[2] == {"month": 3, "label": "2026-03", "quotes": 4, "signed": 1, "signed_amount_ht": 1500.0}
    assert all(m["quotes"] == 0 and m["signed_amount_ht"] == 0.0 for m in months[3:])


def test_monthly_signed_revenue_of_a_year_without_quotes_is_all_zero(repository):
    report = repository.monthly(2025)

    assert len(report["months"]) == 12
    assert all(m["quotes"] == 0 and m["signed"] == 0 for m in report["months"])


# ---------- Installs of a week ----------


def test_week_installs_are_sorted_by_date_with_their_hours(repository):
    report = repository.week_installs(2026, 2)

    assert report["year"] == 2026
    assert report["week"] == 2
    assert report["start"] == date(2026, 1, 5)
    assert report["end"] == date(2026, 1, 11)
    assert report["planned_hours"] == 24.0
    assert [(i["date"], i["excel_row"]) for i in report["installs"]] == [
        (date(2026, 1, 5), 4),
        (date(2026, 1, 7), 3),
    ]
    first = report["installs"][0]
    assert first["team"] == ["Bruno"]
    assert first["client"] == "M. Arnaud"
    assert first["city"] == "Angers"
    assert first["work"] == "Fenêtre PVC 2 vantaux"
    assert first["planned_hours"] == 16.0
    assert first["actual_hours"] is None
    assert report["installs"][1]["team"] == ["Kevin", "Théo"]
    assert report["installs"][1]["actual_hours"] == 12.0


def test_week_installs_of_an_empty_week(repository):
    report = repository.week_installs(2026, 51)

    assert report["installs"] == []
    assert report["planned_hours"] == 0.0
    assert report["start"] == date(2026, 12, 14)


@pytest.mark.parametrize("week", [0, 54])
def test_week_installs_rejects_an_impossible_week(repository, week):
    with pytest.raises(ValueError):
        repository.week_installs(2026, week)

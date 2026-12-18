"""Dashboard: indicators on the cleaned quotes, monthly signed revenue, installs of a week (step 5).

Indicator definitions: docs/etapes/05-tableau-de-bord.md.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.accounting_queries import SqlAccountingRepository
from app.dashboard_queries import SqlDashboardRepository
from app.db import get_engine
from app.domain.quotes import QUOTE_YEAR
from app.routers.devis import DATABASE_UNAVAILABLE, run_query
from app.schemas import InstallHoursOut, KpisOut, MonthlyRevenueOut, ReconciliationOut, WeekInstallsOut

router = APIRouter(prefix="/dashboard", tags=["tableau de bord"])

MIN_YEAR, MAX_YEAR = 2000, 2100


def get_dashboard_repository() -> SqlDashboardRepository:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return SqlDashboardRepository(engine)


def get_today() -> date:
    return date.today()


@router.get("/kpis", response_model=KpisOut)
def kpis(repository: SqlDashboardRepository = Depends(get_dashboard_repository)) -> KpisOut:
    """Quotes signed, lost, open and to qualify (HT), both signature rates, data warnings."""
    return KpisOut(**run_query(repository.kpis))


@router.get("/ca-mensuel", response_model=MonthlyRevenueOut)
def monthly_revenue(
    year: int = Query(QUOTE_YEAR, ge=MIN_YEAR, le=MAX_YEAR),
    repository: SqlDashboardRepository = Depends(get_dashboard_repository),
) -> MonthlyRevenueOut:
    """Signed revenue HT per month of the quote date, the twelve months of ``year``."""
    return MonthlyRevenueOut(**run_query(repository.monthly, year))


def get_accounting_repository() -> SqlAccountingRepository:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return SqlAccountingRepository(engine)


@router.get("/rapprochement", response_model=ReconciliationOut)
def reconciliation(repository: SqlAccountingRepository = Depends(get_accounting_repository)) -> ReconciliationOut:
    """Signed quotes HT vs invoiced (sales account 706) by client, and identified client transfers."""
    return ReconciliationOut(**run_query(repository.reconciliation))


@router.get("/heures", response_model=InstallHoursOut)
def install_hours(repository: SqlDashboardRepository = Depends(get_dashboard_repository)) -> InstallHoursOut:
    """Planned vs actual installation hours."""
    return InstallHoursOut(**run_query(repository.install_hours))


@router.get("/chantiers", response_model=WeekInstallsOut)
def week_installs(
    year: int | None = Query(None, ge=MIN_YEAR, le=MAX_YEAR, description="Année ISO, celle d'aujourd'hui par défaut"),
    week: int | None = Query(None, ge=1, le=53, description="Semaine ISO, celle d'aujourd'hui par défaut"),
    repository: SqlDashboardRepository = Depends(get_dashboard_repository),
    today: date = Depends(get_today),
) -> WeekInstallsOut:
    """Installs planned in an ISO week (Monday to Sunday), current week by default."""
    current = today.isocalendar()
    try:
        report = run_query(repository.week_installs, year or current.year, week or current.week)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return WeekInstallsOut(**report)

"""Accounting entries loaded by scripts/load_accounting.py (step 6): inconsistent entries, listed."""

from fastapi import APIRouter, Depends

from app.accounting_queries import SqlAccountingRepository
from app.routers.dashboard import get_accounting_repository
from app.routers.devis import run_query
from app.schemas import AccountingQualityOut

router = APIRouter(prefix="/compta", tags=["comptabilité"])


@router.get("/qualite", response_model=AccountingQualityOut)
def quality(repository: SqlAccountingRepository = Depends(get_accounting_repository)) -> AccountingQualityOut:
    """Entries with an anomaly (kept, excluded from every sum), by code, and rejected lines."""
    return AccountingQualityOut(**run_query(repository.quality))

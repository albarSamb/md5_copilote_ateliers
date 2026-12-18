"""Scanned supplier invoices (step 9): what was read, the checks against the tariffs, VLM vs OCR scores."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.db import get_engine
from app.invoice_queries import SqlInvoiceRepository
from app.routers.devis import DATABASE_UNAVAILABLE, run_query
from app.schemas import InvoicesOut

router = APIRouter(prefix="/factures", tags=["factures"])


def get_invoice_repository() -> SqlInvoiceRepository:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return SqlInvoiceRepository(engine)


@router.get("", response_model=InvoicesOut)
def invoices(repository: SqlInvoiceRepository = Depends(get_invoice_repository)) -> InvoicesOut:
    """Stored invoices with their lines and anomalies, and the reader comparison on the ground truth."""
    return InvoicesOut(invoices=run_query(repository.invoices), comparison=run_query(repository.comparison))

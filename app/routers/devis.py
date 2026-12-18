"""Read-only access to the cleaned quotes loaded by scripts/load_quotes.py (step 4)."""

import logging
from collections.abc import Callable
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_engine
from app.quote_queries import QuoteFilters, SqlQuoteRepository
from app.schemas import QuoteListOut, QuoteQualityOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/devis", tags=["devis"])

MAX_PAGE_SIZE = 200
MAX_CLIENT_LENGTH = 100
DATABASE_UNAVAILABLE = "Base de données indisponible"
QuoteStatus = Literal["signe", "envoye", "en_attente", "relance", "a_refaire", "perdu", "absent"]


def get_quote_repository() -> SqlQuoteRepository:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return SqlQuoteRepository(engine)


def run_query(fn: Callable, *args):
    try:
        return fn(*args)
    except SQLAlchemyError:
        # Also covers tables not created yet: the quotes have not been loaded.
        logger.exception("SQL query failed")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)


@router.get("", response_model=QuoteListOut)
def list_quotes(
    status_filter: QuoteStatus | None = Query(None, alias="status", description="« absent » : devis sans statut"),
    client: str | None = Query(None, max_length=MAX_CLIENT_LENGTH, description="Partie du nom du client"),
    date_from: date | None = Query(None, description="Date de devis minimale (AAAA-MM-JJ)"),
    date_to: date | None = Query(None, description="Date de devis maximale (AAAA-MM-JJ)"),
    limit: int = Query(100, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
    repository: SqlQuoteRepository = Depends(get_quote_repository),
) -> QuoteListOut:
    """Cleaned quotes, each with its source values, Excel row, lines and anomalies."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="date_from doit précéder date_to")
    filters = QuoteFilters(status=status_filter, client=client, date_from=date_from, date_to=date_to)
    total, items = run_query(repository.list_quotes, filters, limit, offset)
    return QuoteListOut(total=total, items=items)


@router.get("/qualite", response_model=QuoteQualityOut)
def quality_report(repository: SqlQuoteRepository = Depends(get_quote_repository)) -> QuoteQualityOut:
    """Cleaning report: anomalies per code and rows of the sheet that did not become a quote."""
    return QuoteQualityOut(**run_query(repository.quality_report))

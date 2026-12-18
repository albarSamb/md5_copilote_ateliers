"""Old PDF quotes (step 10): what was printed and the checks against the tracker and the tariffs."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.db import get_engine
from app.old_quote_queries import SqlOldQuoteRepository
from app.routers.devis import DATABASE_UNAVAILABLE, run_query
from app.schemas import OldQuotesOut

router = APIRouter(prefix="/devis-anciens", tags=["devis-anciens"])


def get_old_quote_repository() -> SqlOldQuoteRepository:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return SqlOldQuoteRepository(engine)


@router.get("", response_model=OldQuotesOut)
def old_quotes(repository: SqlOldQuoteRepository = Depends(get_old_quote_repository)) -> OldQuotesOut:
    """Stored old quotes with their lines and anomalies."""
    return OldQuotesOut(quotes=run_query(repository.old_quotes))

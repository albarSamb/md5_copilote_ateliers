"""Pre-quotes (step 11): a site note read by the LLM, priced by code, corrected then validated by Bruno.

Nothing is sent to anyone: validation only freezes the sheet. A draft is always shown as not validated.
"""

import logging
import time
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from neo4j.exceptions import DriverError, Neo4jError

from app.agent.note_reader import NoteDraft, NoteReadError, load_referential, read_note
from app.db import get_engine
from app.domain.pre_quote import DraftLine, PreQuoteResult, QuoteContext, price_pre_quote
from app.graph.queries import CatalogRepository
from app.llm.client import LLMClient, LLMError
from app.pre_quote_store import DRAFT, SqlPreQuoteStore
from app.rate_limit import AskLimits
from app.routers.ask import RATE_LIMIT_WINDOW_SECONDS, client_key, get_ask_limits, get_llm_client
from app.routers.devis import DATABASE_UNAVAILABLE, run_query
from app.routers.referentiel import get_catalog_repository
from app.schemas import PreQuoteCreate, PreQuoteInput, PreQuoteOut, PreQuoteSummaryOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/pre-devis", tags=["pré-devis"])

NOT_FOUND = "Pré-devis introuvable."
ALREADY_VALIDATED = "Pré-devis déjà validé : il ne peut plus être modifié."
INCOMPLETE = "Fiche incomplète : chaque ligne doit avoir un produit, une quantité et une TVA avant validation."


def get_pre_quote_store() -> SqlPreQuoteStore:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return run_query(SqlPreQuoteStore, engine)


def _money(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def pricing_dict(result: PreQuoteResult) -> dict:
    return {
        "lines": [
            {"position": line.position, "description": line.description, "ref": line.ref,
             "designation": line.designation, "quantity": _money(line.quantity),
             "sale_price_ht": _money(line.sale_price_ht), "install_hours": _money(line.install_hours),
             "install_ht": _money(line.install_ht), "unit_price_ht": _money(line.unit_price_ht),
             "total_ht": _money(line.total_ht), "vat_rule": line.vat_rule, "vat_rate": _money(line.vat_rate)}
            for line in result.lines
        ],
        "surcharges": list(result.surcharges),
        "surcharge_pct": float(result.surcharge_pct),
        "total_ht": float(result.total_ht),
        "vat": [{"rate": float(v.rate), "base_ht": float(v.base_ht), "amount": float(v.amount)} for v in result.vat],
        "total_vat": _money(result.total_vat),
        "total_ttc": _money(result.total_ttc),
        "warnings": list(result.warnings),
        "infos": list(result.infos),
        "complete": result.complete,
    }


def _input_dict(client, context: QuoteContext, lines, questions) -> dict:
    return {
        "client": client,
        "context": {"dwelling_over_2_years": context.dwelling_over_2_years, "usage": context.usage,
                    "floor_without_lift": context.floor_without_lift, "full_removal": context.full_removal,
                    "city_centre": context.city_centre},
        "lines": [{"description": line.description, "ref": line.ref, "quantity": _money(line.quantity)}
                  for line in lines],
        "questions": list(questions),
    }


def _referential(repository: CatalogRepository):
    try:
        return load_referential(repository)
    except (DriverError, Neo4jError):
        logger.exception("Neo4j query failed")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Neo4j indisponible")


def _price(context: QuoteContext, lines, referential) -> PreQuoteResult:
    products, surcharges, agreements = referential
    return price_pre_quote(lines, context, products, surcharges, agreements, date.today())


def _found(store: SqlPreQuoteStore, quote_id: int) -> dict:
    quote = run_query(store.get, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return quote


@router.post("", response_model=PreQuoteOut, status_code=status.HTTP_201_CREATED)
def create(
    body: PreQuoteCreate,
    request: Request,
    llm: LLMClient = Depends(get_llm_client),
    repository: CatalogRepository = Depends(get_catalog_repository),
    limits: AskLimits = Depends(get_ask_limits),
    store: SqlPreQuoteStore = Depends(get_pre_quote_store),
) -> PreQuoteOut:
    """Read a site note into a priced draft. The LLM picks products and quantities; the code prices."""
    if not limits.allow(client_key(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="Trop de demandes : réessayez dans une minute.",
                            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)})
    started = time.perf_counter()
    referential = _referential(repository)
    try:
        draft: NoteDraft = read_note(body.note, llm, referential[0])
    except NoteReadError as exc:
        logger.warning("Unusable note answer: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail="Lecture de la note impossible : réessayez.")
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except LLMError as exc:
        logger.warning("LLM failure: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Copilote indisponible (LLM)")
    result = _price(draft.context, draft.lines, referential)
    duration_ms = round((time.perf_counter() - started) * 1000)
    quote_id = run_query(lambda: store.create(
        client=draft.client, note=body.note.strip(),
        saisie=_input_dict(draft.client, draft.context, draft.lines, draft.questions),
        chiffrage=pricing_dict(result), totals=(result.total_ht, result.total_ttc),
        model=getattr(llm, "model", None), duration_ms=duration_ms))
    logger.info("pre-quote %s read in %d ms", quote_id, duration_ms)
    return PreQuoteOut(**_found(store, quote_id))


@router.get("", response_model=list[PreQuoteSummaryOut])
def list_pre_quotes(store: SqlPreQuoteStore = Depends(get_pre_quote_store)) -> list[PreQuoteSummaryOut]:
    """Latest pre-quotes first."""
    return [
        PreQuoteSummaryOut(id=q["id"], created_at=q["created_at"], status=q["status"], client=q["client"],
                           total_ht=q["pricing"]["total_ht"], total_ttc=q["pricing"]["total_ttc"],
                           complete=q["pricing"]["complete"])
        for q in run_query(store.list)
    ]


@router.get("/{quote_id}", response_model=PreQuoteOut)
def get_pre_quote(quote_id: int, store: SqlPreQuoteStore = Depends(get_pre_quote_store)) -> PreQuoteOut:
    return PreQuoteOut(**_found(store, quote_id))


@router.put("/{quote_id}", response_model=PreQuoteOut)
def correct(
    quote_id: int,
    body: PreQuoteInput,
    repository: CatalogRepository = Depends(get_catalog_repository),
    store: SqlPreQuoteStore = Depends(get_pre_quote_store),
) -> PreQuoteOut:
    """Bruno's corrections (products, quantities, context): priced again by code, no LLM call."""
    if _found(store, quote_id)["status"] != DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=ALREADY_VALIDATED)
    context = QuoteContext(**body.context.model_dump())
    lines = [DraftLine(line.description.strip(), (line.ref or "").strip().upper() or None,
                       None if line.quantity is None else Decimal(str(line.quantity)))
             for line in body.lines]
    result = _price(context, lines, _referential(repository))
    client = body.client.strip() if body.client and body.client.strip() else None
    updated = run_query(lambda: store.update_draft(
        quote_id, client=client, saisie=_input_dict(client, context, lines, body.questions),
        chiffrage=pricing_dict(result), totals=(result.total_ht, result.total_ttc)))
    if not updated:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=ALREADY_VALIDATED)
    return PreQuoteOut(**_found(store, quote_id))


@router.post("/{quote_id}/valider", response_model=PreQuoteOut)
def validate(quote_id: int, store: SqlPreQuoteStore = Depends(get_pre_quote_store)) -> PreQuoteOut:
    """Bruno validates a complete draft: its prices are frozen. Nothing is sent."""
    quote = _found(store, quote_id)
    if quote["status"] != DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=ALREADY_VALIDATED)
    if not quote["pricing"]["complete"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=INCOMPLETE)
    if not run_query(store.validate, quote_id):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=ALREADY_VALIDATED)
    return PreQuoteOut(**_found(store, quote_id))

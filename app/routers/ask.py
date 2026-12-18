"""POST /api/ask: a question to the referential, answered by the copilot agent."""

import logging
from dataclasses import asdict
from datetime import date
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request, status
from neo4j.exceptions import DriverError, Neo4jError

from app.agent.copilot import answer_question
from app.agent.tools import AskContext, Toolbox
from app.config import get_settings
from app.graph.queries import CatalogRepository
from app.llm.client import LLMClient, LLMError, OpenAICompatibleClient
from app.rate_limit import AskLimits, RateLimiter
from app.routers.referentiel import get_catalog_repository
from app.schemas import AskRequest, AskResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["copilote"])

RATE_LIMIT_WINDOW_SECONDS = 60


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    return OpenAICompatibleClient(
        api_key=settings.groq_api_key, model=settings.llm_model, base_url=settings.llm_base_url
    )


@lru_cache
def get_ask_limits() -> AskLimits:
    settings = get_settings()
    return AskLimits(
        per_client=RateLimiter(settings.ask_limit_per_client, RATE_LIMIT_WINDOW_SECONDS),
        global_=RateLimiter(settings.ask_limit_global, RATE_LIMIT_WINDOW_SECONDS),
    )


def client_key(request: Request) -> str:
    # Behind Render's proxy, the last X-Forwarded-For entry is the one the proxy added.
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    if hops:
        return hops[-1]
    return request.client.host if request.client else "unknown"


@router.post("/ask", response_model=AskResponse)
def ask(
    body: AskRequest,
    request: Request,
    llm: LLMClient = Depends(get_llm_client),
    repository: CatalogRepository = Depends(get_catalog_repository),
    limits: AskLimits = Depends(get_ask_limits),
) -> AskResponse:
    """Answer a question about products, VAT, rules, surcharges and supplier agreements,
    with sources taken from the referential."""
    if not limits.allow(client_key(request)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de questions : réessayez dans une minute.",
            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)},
        )
    toolbox = Toolbox(repository, AskContext(**body.context.model_dump()), today=date.today())
    try:
        answer = answer_question(body.question, llm, toolbox)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except LLMError as exc:
        logger.warning("LLM failure: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Copilote indisponible (LLM)")
    except (DriverError, Neo4jError):
        logger.exception("Neo4j query failed")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Neo4j indisponible")

    logger.info("ask answered: model=%s tokens=%d latency_ms=%d", answer.model, answer.tokens, answer.latency_ms)
    return AskResponse(
        answer=answer.text,
        sources=[asdict(source) for source in answer.sources],
        warnings=list(answer.warnings),
        missing_context=list(answer.missing_context),
        grounded=answer.grounded,
        tool_calls=[asdict(trace) for trace in answer.tool_calls],
        model=answer.model,
        tokens=answer.tokens,
        latency_ms=answer.latency_ms,
    )

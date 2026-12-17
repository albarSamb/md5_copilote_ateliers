"""Service health and Neo4j keep-alive."""

import logging
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.db import check_postgres
from app.graph.neo4j_client import check_neo4j, write_heartbeat
from app.schemas import HealthStatus, KeepaliveResult

logger = logging.getLogger(__name__)

router = APIRouter(tags=["santé"])


# Dependencies return callables so tests can replace them with doubles.
def get_postgres_probe() -> Callable[[], bool]:
    return check_postgres


def get_neo4j_probe() -> Callable[[], bool]:
    return check_neo4j


def get_heartbeat_writer() -> Callable[[], str]:
    return write_heartbeat


@router.get("/health", response_model=HealthStatus)
def health(
    response: Response,
    postgres_probe: Callable[[], bool] = Depends(get_postgres_probe),
    neo4j_probe: Callable[[], bool] = Depends(get_neo4j_probe),
) -> HealthStatus:
    """Report whether Postgres and Neo4j are reachable (503 if one of them is not)."""
    result = HealthStatus(postgres=postgres_probe(), neo4j=neo4j_probe())
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.post("/keepalive", response_model=KeepaliveResult)
def keepalive(writer: Callable[[], str] = Depends(get_heartbeat_writer)) -> KeepaliveResult:
    """Write a heartbeat in Neo4j so that the Aura Free instance is not paused."""
    try:
        heartbeat_at = writer()
    except Exception:
        logger.exception("Heartbeat write failed")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Neo4j indisponible")
    return KeepaliveResult(heartbeat_at=heartbeat_at)

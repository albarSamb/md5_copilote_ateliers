"""Alerts (steps 7, 9, 10): computed on demand from Postgres (quotes, installs, invoices, old quotes)
and the graph (agreements).

Rule definitions: docs/etapes/07-alertes-anomalies.md.
"""

import logging
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from neo4j.exceptions import DriverError, Neo4jError

from app.alert_queries import SqlAlertRepository
from app.db import get_engine
from app.domain.alerts import (
    RULE_LABELS,
    Alert,
    agreement_alerts,
    install_overrun_alerts,
    invoice_price_alerts,
    missing_actual_alerts,
    old_quote_vat_alerts,
    quote_follow_up_alerts,
    reduced_vat_alerts,
)
from app.domain.catalog import Agreement
from app.graph.neo4j_client import get_driver
from app.graph.queries import CatalogRepository, Neo4jCatalogRepository
from app.routers.dashboard import get_today
from app.routers.devis import DATABASE_UNAVAILABLE, run_query
from app.schemas import AlertsOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/alertes", tags=["alertes"])

GRAPH_SOURCE = "graphe"


def get_alert_repository() -> SqlAlertRepository:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DATABASE_UNAVAILABLE)
    return SqlAlertRepository(engine)


def get_agreement_repository() -> CatalogRepository | None:
    """The graph repository, or None when Neo4j is not configured."""
    return Neo4jCatalogRepository() if get_driver() is not None else None


def _agreements(repository: CatalogRepository | None) -> list[Agreement] | None:
    """Agreements from the graph, or None when the graph cannot be read (other alerts still shown)."""
    if repository is None:
        return None
    try:
        records = repository.list_agreements()
    except (DriverError, Neo4jError):
        logger.exception("Neo4j query failed")
        return None
    return [
        Agreement(supplier=record["supplier"], active=record["active"],
                  discount_pct=Decimal(str(record["discount_pct"])), end_date=record["end_date"])
        for record in records
    ]


def _plain(value):
    return float(value) if isinstance(value, Decimal) else value


def _out(alert: Alert) -> dict:
    return {"rule": alert.rule, "ref": alert.ref, "message": alert.message,
            "facts": {key: _plain(value) for key, value in alert.facts.items()}}


@router.get("", response_model=AlertsOut)
def alerts(
    repository: SqlAlertRepository = Depends(get_alert_repository),
    catalog: CatalogRepository | None = Depends(get_agreement_repository),
    today: date = Depends(get_today),
) -> AlertsOut:
    """Every alert of the day, grouped by rule in a fixed order; a source that cannot be read is named."""
    quotes = run_query(repository.quotes)
    installs = run_query(repository.installs)
    agreements = _agreements(catalog)
    found = (
        quote_follow_up_alerts(quotes, today)
        + reduced_vat_alerts(quotes)
        + install_overrun_alerts(installs)
        + missing_actual_alerts(installs, today)
        + invoice_price_alerts(run_query(repository.invoice_price_anomalies))
        + old_quote_vat_alerts(run_query(repository.old_quote_vat_anomalies))
    )
    unavailable = []
    if agreements is None:
        unavailable.append(GRAPH_SOURCE)
    else:
        found = agreement_alerts(agreements, today) + found
    computed = [rule for rule in RULE_LABELS if agreements is not None or not rule.startswith("accord_")]
    groups = [
        {"rule": rule, "label": RULE_LABELS[rule],
         "alerts": [_out(alert) for alert in found if alert.rule == rule]}
        for rule in computed
    ]
    for group in groups:
        group["count"] = len(group["alerts"])
    return AlertsOut(date=today, total=len(found), groups=groups, unavailable_sources=unavailable)

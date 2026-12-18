"""Read-only access to the referential: products, VAT rate, supplier agreements.

These routes are also the tools of the copilot agent (step 3).
"""

import logging
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from neo4j.exceptions import DriverError, Neo4jError

from app.domain.agreements import agreement_in_force
from app.domain.catalog import Agreement
from app.domain.vat import SiteContext, vat_for
from app.graph.queries import CatalogRepository, Neo4jCatalogRepository
from app.schemas import AgreementOut, ProductOut, VatOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/referentiel", tags=["référentiel"])

MAX_SEARCH_RESULTS = 50
MAX_QUERY_LENGTH = 100
PRODUCT_NOT_FOUND = "Produit introuvable"


def get_catalog_repository() -> CatalogRepository:
    return Neo4jCatalogRepository()


@contextmanager
def _graph_errors():
    try:
        yield
    except (DriverError, Neo4jError):
        logger.exception("Neo4j query failed")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Neo4j indisponible")


def _call(fn: Callable, *args):
    with _graph_errors():
        return fn(*args)


@router.get("/produits", response_model=list[ProductOut])
def search_products(
    q: str = Query("", max_length=MAX_QUERY_LENGTH, description="Référence, désignation, catégorie ou fournisseur"),
    limit: int = Query(20, ge=1, le=MAX_SEARCH_RESULTS),
    repository: CatalogRepository = Depends(get_catalog_repository),
) -> list[dict]:
    return _call(repository.search_products, q, limit)


@router.get("/produits/{ref}", response_model=ProductOut)
def get_product(ref: str, repository: CatalogRepository = Depends(get_catalog_repository)) -> dict:
    product = _call(repository.get_product, ref)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=PRODUCT_NOT_FOUND)
    return product


@router.get("/produits/{ref}/tva", response_model=VatOut)
def product_vat(
    ref: str,
    dwelling_over_2_years: bool = Query(..., description="Logement achevé depuis plus de 2 ans"),
    usage: Literal["residential", "professional"] = Query(..., description="Habitation ou local professionnel"),
    repository: CatalogRepository = Depends(get_catalog_repository),
) -> VatOut:
    """Applicable VAT rate, computed by code (not by the LLM), with its regulatory source."""
    product = _call(repository.get_product, ref)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=PRODUCT_NOT_FOUND)

    perf = product["perf_value"]
    decision = vat_for(
        product["category"],
        None if perf is None else Decimal(str(perf)),
        SiteContext(dwelling_over_2_years=dwelling_over_2_years, usage=usage),
    )
    rule = _call(repository.get_vat_rule, decision.rule_code)
    if rule is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Règle {decision.rule_code} absente du graphe : référentiel non chargé",
        )
    return VatOut(
        product_ref=product["ref"],
        category=product["category"],
        perf_indicator=product["perf_indicator"],
        perf_value=perf,
        rate=float(decision.rate),
        rule_code=decision.rule_code,
        rule_label=rule["label"],
        mention=rule["mention"],
        source=rule["source"],
        warnings=list(decision.warnings),
    )


@router.get("/accords", response_model=list[AgreementOut])
def list_agreements(
    on: date | None = Query(None, alias="date", description="Date de référence (AAAA-MM-JJ), aujourd'hui par défaut"),
    repository: CatalogRepository = Depends(get_catalog_repository),
) -> list[AgreementOut]:
    day = on or date.today()
    result = []
    for record in _call(repository.list_agreements):
        agreement = Agreement(
            supplier=record["supplier"],
            active=record["active"],
            discount_pct=Decimal(str(record["discount_pct"])),
            end_date=record["end_date"],
        )
        result.append(
            AgreementOut(
                supplier=agreement.supplier,
                active=agreement.active,
                discount_pct=float(agreement.discount_pct),
                end_date=agreement.end_date,
                in_force=agreement_in_force(agreement, day),
            )
        )
    return result

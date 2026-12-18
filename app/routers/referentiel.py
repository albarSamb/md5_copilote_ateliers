"""Read-only access to the referential: products, VAT rate, supplier agreements.

These routes are also the tools of the copilot agent (step 3).
"""

import logging
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from neo4j.exceptions import DriverError, Neo4jError

from app.domain.vat import SiteContext
from app.graph.queries import CatalogRepository, Neo4jCatalogRepository
from app.schemas import AgreementOut, ProductOut, VatOut
from app import services
from app.services import ProductNotFound, RuleMissing, agreements_on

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
    site = SiteContext(dwelling_over_2_years=dwelling_over_2_years, usage=usage)
    try:
        return VatOut(**_call(services.product_vat, repository, ref, site))
    except ProductNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=PRODUCT_NOT_FOUND)
    except RuleMissing as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Règle {exc} absente du graphe : référentiel non chargé",
        )


@router.get("/accords", response_model=list[AgreementOut])
def list_agreements(
    on: date | None = Query(None, alias="date", description="Date de référence (AAAA-MM-JJ), aujourd'hui par défaut"),
    repository: CatalogRepository = Depends(get_catalog_repository),
) -> list[AgreementOut]:
    return [AgreementOut(**item) for item in _call(agreements_on, repository, on or date.today())]

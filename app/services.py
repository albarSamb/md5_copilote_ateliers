"""Referential use cases shared by the API routes and the agent tools."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.domain.agreements import agreement_in_force
from app.domain.catalog import Agreement
from app.domain.vat import SiteContext, vat_for
from app.graph.queries import CatalogRepository

HOURS_PRECISION = Decimal("0.01")


class ProductNotFound(LookupError):
    pass


class RuleMissing(LookupError):
    """A VAT rule decided by the code is absent from the graph (referential not loaded)."""


def _decimal(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def product_vat(repository: CatalogRepository, ref: str, site: SiteContext) -> dict:
    product = repository.get_product(ref)
    if product is None:
        raise ProductNotFound(ref)
    decision = vat_for(product["category"], _decimal(product["perf_value"]), site)
    rule = repository.get_vat_rule(decision.rule_code)
    if rule is None:
        raise RuleMissing(decision.rule_code)
    return {
        "product_ref": product["ref"],
        "category": product["category"],
        "perf_indicator": product["perf_indicator"],
        "perf_value": product["perf_value"],
        "rate": float(decision.rate),
        "rule_code": decision.rule_code,
        "rule_label": rule["label"],
        "mention": rule["mention"],
        "source": rule["source"],
        "warnings": list(decision.warnings),
    }


def agreements_on(repository: CatalogRepository, day: date) -> list[dict]:
    result = []
    for record in repository.list_agreements():
        agreement = Agreement(
            supplier=record["supplier"],
            active=record["active"],
            discount_pct=Decimal(str(record["discount_pct"])),
            end_date=record["end_date"],
        )
        result.append(
            {
                "supplier": agreement.supplier,
                "active": agreement.active,
                "discount_pct": float(agreement.discount_pct),
                "end_date": agreement.end_date,
                "in_force": agreement_in_force(agreement, day),
            }
        )
    return result


def extra_install_hours(install_hours: float, pct: float) -> float:
    """Additional hours for a surcharge: install time x percentage, rounded half up to 0.01 h."""
    hours = Decimal(str(install_hours)) * Decimal(str(pct)) / 100
    return float(hours.quantize(HOURS_PRECISION, rounding=ROUND_HALF_UP))

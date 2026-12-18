"""Build the catalog from the referential workbook sheets."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.catalog import (
    Agreement,
    Product,
    Row,
    Surcharge,
    VatRule,
    agreement_from_row,
    product_from_row,
    split_rules,
)
from app.domain.vat import RATES

SHEET_PRODUCTS = "Grille_Tarifs_Fournisseurs"
SHEET_RULES = "Regles_RGE_2026"
SHEET_AGREEMENTS = "Accords_Fournisseurs"
SHEETS = (SHEET_PRODUCTS, SHEET_RULES, SHEET_AGREEMENTS)


@dataclass(frozen=True)
class Catalog:
    products: list[Product]
    agreements: list[Agreement]
    vat_rules: list[VatRule]
    surcharges: list[Surcharge]


def check_vat_rates(vat_rules: Sequence[VatRule]) -> None:
    """Fail if the workbook's VAT rules differ from the rates coded in app.domain.vat."""
    from_workbook = {rule.code: rule.rate for rule in vat_rules}
    if set(from_workbook) != set(RATES):
        raise ValueError(
            f"VAT rule codes differ: workbook {sorted(from_workbook)}, code {sorted(RATES)}"
        )
    mismatched = [code for code, rate in RATES.items() if from_workbook[code] != rate]
    if mismatched:
        raise ValueError(f"VAT rates differ between workbook and code for: {mismatched}")


def _check_unique(keys: Sequence[str], what: str) -> None:
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise ValueError(f"Duplicate {what}: {duplicates}")


def catalog_from_sheets(sheets: Mapping[str, Sequence[Row]]) -> Catalog:
    missing = [name for name in SHEETS if name not in sheets]
    if missing:
        raise ValueError(f"Missing sheets: {missing}")

    products = [product_from_row(row) for row in sheets[SHEET_PRODUCTS]]
    agreements = [agreement_from_row(row) for row in sheets[SHEET_AGREEMENTS]]
    vat_rules, surcharges = split_rules(sheets[SHEET_RULES])

    _check_unique([product.ref for product in products], "product refs")
    _check_unique([agreement.supplier for agreement in agreements], "agreement suppliers")
    check_vat_rates(vat_rules)
    return Catalog(products, agreements, vat_rules, surcharges)

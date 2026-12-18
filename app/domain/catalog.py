"""Referential objects (products, agreements, VAT rules, surcharges) built from spreadsheet rows."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.domain.parsing import (
    parse_amount,
    parse_date,
    parse_hours,
    parse_number,
    parse_percent,
    parse_yes_no,
)

# The spreadsheet has a single "Coef_Uw_Thermique" column, but its meaning depends on the
# category: Uw for windows, Ud for doors, Delta R for shutters, nothing for furniture.
CATEGORY_PERF_INDICATOR: dict[str, str | None] = {
    "Fenêtres Alu": "Uw",
    "Fenêtres PVC": "Uw",
    "Fenêtres Bois": "Uw",
    "Baies Vitrées": "Uw",
    "Portes d'entrée": "Ud",
    "Volets Roulants": "DeltaR",
    "Agencement sur mesure": None,
}

# Rows MAJ-* of Regles_RGE_2026 are install-time surcharges, not VAT rules.
SURCHARGE_PREFIX = "MAJ-"

Row = Mapping[str, object]


@dataclass(frozen=True)
class Product:
    ref: str
    category: str
    supplier: str
    designation: str | None
    dimensions: str | None
    purchase_price_ht: Decimal | None
    margin_coef: Decimal | None
    base_sale_price_ht: Decimal | None
    install_hours: Decimal | None
    hourly_rate_ht: Decimal | None
    perf_value: Decimal | None
    perf_indicator: str | None
    source: str | None


@dataclass(frozen=True)
class Agreement:
    supplier: str
    active: bool
    discount_pct: Decimal
    end_date: date


@dataclass(frozen=True)
class VatRule:
    code: str
    label: str | None
    condition: str | None
    threshold: str | None
    rate: Decimal
    mention: str | None
    source: str | None


@dataclass(frozen=True)
class Surcharge:
    code: str
    label: str | None
    condition: str | None
    install_time_pct: Decimal
    mention: str | None
    source: str | None


def _optional_text(row: Row, key: str) -> str | None:
    value = row.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required_text(row: Row, key: str) -> str:
    text = _optional_text(row, key)
    if text is None:
        raise ValueError(f"Missing value for {key}")
    return text


def product_from_row(row: Row) -> Product:
    ref = _required_text(row, "Ref_Produit")
    category = _required_text(row, "Categorie")
    if category not in CATEGORY_PERF_INDICATOR:
        raise ValueError(f"Unknown category for {ref}: {category!r}")
    return Product(
        ref=ref,
        category=category,
        supplier=_required_text(row, "Fournisseur"),
        designation=_optional_text(row, "Designation"),
        dimensions=_optional_text(row, "Dimensions_Standard"),
        purchase_price_ht=parse_amount(row.get("Prix_Achat_HT")),
        margin_coef=parse_number(row.get("Coefficient_Marge")),
        base_sale_price_ht=parse_amount(row.get("Prix_Vente_Base_HT")),
        install_hours=parse_hours(row.get("Temps_Pose_Heures")),
        hourly_rate_ht=parse_amount(row.get("Taux_Horaire_Pose_HT")),
        perf_value=parse_number(row.get("Coef_Uw_Thermique")),
        perf_indicator=CATEGORY_PERF_INDICATOR[category],
        source=_optional_text(row, "Source_Catalogue"),
    )


def agreement_from_row(row: Row) -> Agreement:
    supplier = _required_text(row, "Fournisseur")
    discount = parse_percent(row.get("Remise_Negociee_Pct"))
    if discount is None:
        raise ValueError(f"Missing discount for {supplier}")
    return Agreement(
        supplier=supplier,
        active=parse_yes_no(row.get("Accord_Actif")),
        discount_pct=discount,
        end_date=parse_date(row.get("Date_Fin_Accord")),
    )


def split_rules(rows: Iterable[Row]) -> tuple[list[VatRule], list[Surcharge]]:
    """Separate real VAT rules from install-time surcharges."""
    vat_rules: list[VatRule] = []
    surcharges: list[Surcharge] = []
    for row in rows:
        code = _required_text(row, "Code_Regle")
        common = {
            "code": code,
            "label": _optional_text(row, "Categorie_Regle"),
            "condition": _optional_text(row, "Condition_Declenchement"),
            "mention": _optional_text(row, "Mention_Obligatoire_Devis"),
            "source": _optional_text(row, "Source_Reglementaire"),
        }
        if code.startswith(SURCHARGE_PREFIX):
            pct = parse_percent(row.get("Majoration_Temps_Pose_Pct"))
            if pct is None:
                raise ValueError(f"Missing surcharge percentage for {code}")
            surcharges.append(Surcharge(install_time_pct=pct, **common))
            continue
        rate = parse_percent(row.get("Taux_TVA_Applicable"))
        if rate is None:
            raise ValueError(f"Missing VAT rate for {code}")
        vat_rules.append(
            VatRule(threshold=_optional_text(row, "Seuil_Technique_Uw"), rate=rate, **common)
        )
    return vat_rules, surcharges

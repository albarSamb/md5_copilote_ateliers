"""Applicable VAT rate for a product on a given site. Deterministic: never left to the LLM."""

from dataclasses import dataclass
from decimal import Decimal

STANDARD_RULE = "TVA-NEUF-AGENC-06"
INTERMEDIATE_RULE = "TVA-RENO-STD-05"
WINDOW_RULE = "RGE-FEN-01"

RATES: dict[str, Decimal] = {
    WINDOW_RULE: Decimal("5.5"),
    "RGE-BAIE-02": Decimal("5.5"),
    "RGE-PORTE-03": Decimal("5.5"),
    "RGE-VOLET-04": Decimal("5.5"),
    INTERMEDIATE_RULE: Decimal("10"),
    STANDARD_RULE: Decimal("20"),
}
STANDARD_RATE = RATES[STANDARD_RULE]

USAGES = {"residential", "professional"}

WARNING_CERTIFICATE = "Taux réduit : attestation TVA du client à obtenir avant facturation."
WARNING_SW = "Facteur solaire Sw ≥ 0,3 non renseigné dans votre catalogue : à vérifier."
WARNING_NO_PERF = "Performance thermique non renseignée : éligibilité RGE non vérifiable."


@dataclass(frozen=True)
class Threshold:
    rule_code: str
    operator: str
    limit: Decimal

    def is_met(self, value: Decimal) -> bool:
        if self.operator == "<=":
            return value <= self.limit
        return value > self.limit


# Category -> RGE rule. None: never eligible to a reduced rate.
CATEGORY_THRESHOLD: dict[str, Threshold | None] = {
    "Fenêtres Alu": Threshold(WINDOW_RULE, "<=", Decimal("1.30")),
    "Fenêtres PVC": Threshold(WINDOW_RULE, "<=", Decimal("1.30")),
    "Fenêtres Bois": Threshold(WINDOW_RULE, "<=", Decimal("1.30")),
    "Baies Vitrées": Threshold("RGE-BAIE-02", "<=", Decimal("1.40")),
    "Portes d'entrée": Threshold("RGE-PORTE-03", "<=", Decimal("1.40")),
    "Volets Roulants": Threshold("RGE-VOLET-04", ">", Decimal("0.22")),
    "Agencement sur mesure": None,
}


@dataclass(frozen=True)
class SiteContext:
    dwelling_over_2_years: bool
    usage: str

    def __post_init__(self) -> None:
        if self.usage not in USAGES:
            raise ValueError(f"Unknown usage {self.usage!r}, expected one of {sorted(USAGES)}")


@dataclass(frozen=True)
class VatDecision:
    rule_code: str
    rate: Decimal
    warnings: tuple[str, ...]


def _decision(rule_code: str, *warnings: str) -> VatDecision:
    rate = RATES[rule_code]
    if rate < STANDARD_RATE:
        warnings = (*warnings, WARNING_CERTIFICATE)
    return VatDecision(rule_code=rule_code, rate=rate, warnings=warnings)


def vat_for(category: str, perf_value: Decimal | None, context: SiteContext) -> VatDecision:
    if category not in CATEGORY_THRESHOLD:
        raise ValueError(f"Unknown category {category!r}")
    threshold = CATEGORY_THRESHOLD[category]
    if threshold is None or context.usage != "residential" or not context.dwelling_over_2_years:
        return _decision(STANDARD_RULE)
    if perf_value is None:
        return _decision(INTERMEDIATE_RULE, WARNING_NO_PERF)
    if not threshold.is_met(perf_value):
        return _decision(INTERMEDIATE_RULE)
    if threshold.rule_code == WINDOW_RULE:
        return _decision(threshold.rule_code, WARNING_SW)
    return _decision(threshold.rule_code)

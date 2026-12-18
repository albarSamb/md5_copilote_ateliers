"""Pre-quote pricing (step 11): pure functions. The LLM only reads the note; every amount is computed here.

Line price HT = quantity x (base sale price HT + install hours x hourly rate x (1 + sum of surcharges %)).
Supplier agreements lower Bruno's purchase price: they are shown, never applied to the client price.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.domain.agreements import agreement_in_force
from app.domain.catalog import Agreement, Product, Surcharge
from app.domain.vat import USAGES, SiteContext, vat_for

FULL_REMOVAL = "MAJ-CHNT-DEPOSE-07"
NO_LIFT = "MAJ-CHNT-ACCES-08"
CITY_CENTRE = "MAJ-CHNT-CENTRE-09"
CENT = Decimal("0.01")

WARNING_NO_LINE = "Aucun ouvrage reconnu dans la note."
WARNING_AGE = "Âge du logement non précisé : TVA non calculée."
WARNING_USAGE = "Usage du local (habitation ou professionnel) non précisé : TVA non calculée."


@dataclass(frozen=True)
class QuoteContext:
    dwelling_over_2_years: bool | None = None
    usage: str | None = None
    floor_without_lift: bool = False
    full_removal: bool = False
    city_centre: bool = False

    def __post_init__(self) -> None:
        if self.usage is not None and self.usage not in USAGES:
            raise ValueError(f"Unknown usage {self.usage!r}, expected one of {sorted(USAGES)}")

    def surcharge_codes(self) -> set[str]:
        flags = {FULL_REMOVAL: self.full_removal, NO_LIFT: self.floor_without_lift, CITY_CENTRE: self.city_centre}
        return {code for code, on in flags.items() if on}


@dataclass(frozen=True)
class DraftLine:
    description: str
    ref: str | None
    quantity: Decimal | None


@dataclass(frozen=True)
class PricedLine:
    position: int
    description: str
    ref: str | None
    designation: str | None
    quantity: Decimal | None
    sale_price_ht: Decimal | None
    install_hours: Decimal | None
    install_ht: Decimal | None
    unit_price_ht: Decimal | None
    total_ht: Decimal | None
    vat_rule: str | None
    vat_rate: Decimal | None


@dataclass(frozen=True)
class VatAmount:
    rate: Decimal
    base_ht: Decimal
    amount: Decimal


@dataclass(frozen=True)
class PreQuoteResult:
    lines: tuple[PricedLine, ...]
    surcharges: tuple[str, ...]
    surcharge_pct: Decimal
    total_ht: Decimal
    vat: tuple[VatAmount, ...]
    total_vat: Decimal | None
    total_ttc: Decimal | None
    warnings: tuple[str, ...]
    infos: tuple[str, ...]
    complete: bool


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _percent(value: Decimal) -> str:
    return f"{value.normalize():f}".replace(".", ",")


def _unpriced(position: int, line: DraftLine, product: Product | None = None) -> PricedLine:
    return PricedLine(position, line.description, line.ref, product.designation if product else None,
                      line.quantity, None, None, None, None, None, None, None)


def price_pre_quote(
    lines: Iterable[DraftLine],
    context: QuoteContext,
    products: Iterable[Product],
    surcharges: Iterable[Surcharge],
    agreements: Iterable[Agreement],
    today: date,
) -> PreQuoteResult:
    catalog = {product.ref: product for product in products}
    wanted = context.surcharge_codes()
    applied = [s for s in surcharges if s.code in wanted]
    surcharge_pct = sum((s.install_time_pct for s in applied), Decimal("0"))
    time_factor = 1 + surcharge_pct / 100
    site = None
    if context.dwelling_over_2_years is not None and context.usage is not None:
        site = SiteContext(context.dwelling_over_2_years, context.usage)

    priced: list[PricedLine] = []
    line_warnings: list[str] = []
    vat_warnings: list[str] = []
    suppliers: list[str] = []
    for position, line in enumerate(lines, start=1):
        if line.ref is None:
            line_warnings.append(
                f"ligne {position} : aucun produit de votre catalogue ne correspond à « {line.description} »")
            priced.append(_unpriced(position, line))
            continue
        product = catalog.get(line.ref)
        if product is None:
            line_warnings.append(f"ligne {position} : référence inconnue {line.ref}")
            priced.append(_unpriced(position, line))
            continue
        if None in (product.base_sale_price_ht, product.install_hours, product.hourly_rate_ht):
            line_warnings.append(f"ligne {position} : prix ou temps de pose absent de votre catalogue pour {line.ref}")
            priced.append(_unpriced(position, line, product))
            continue

        hours = product.install_hours * time_factor
        install_ht = _cents(hours * product.hourly_rate_ht)
        unit_price = product.base_sale_price_ht + install_ht
        total = None
        if line.quantity is None:
            line_warnings.append(f"ligne {position} : quantité absente")
        elif line.quantity <= 0:
            line_warnings.append(f"ligne {position} : quantité invalide ({line.quantity})")
        else:
            total = _cents(unit_price * line.quantity)
        vat_rule = vat_rate = None
        if site is not None:
            decision = vat_for(product.category, product.perf_value, site)
            vat_rule, vat_rate = decision.rule_code, decision.rate
            vat_warnings += [w for w in decision.warnings if w not in vat_warnings]
        if product.supplier not in suppliers:
            suppliers.append(product.supplier)
        priced.append(PricedLine(position, line.description, line.ref, product.designation, line.quantity,
                                 product.base_sale_price_ht, hours, install_ht, unit_price, total, vat_rule,
                                 vat_rate))

    total_ht = _cents(sum((p.total_ht for p in priced if p.total_ht is not None), Decimal("0")))
    context_warnings = []
    if context.dwelling_over_2_years is None:
        context_warnings.append(WARNING_AGE)
    if context.usage is None:
        context_warnings.append(WARNING_USAGE)

    vat: tuple[VatAmount, ...] = ()
    total_vat = total_ttc = None
    if site is not None:
        bases: dict[Decimal, Decimal] = {}
        for p in priced:
            if p.total_ht is not None and p.vat_rate is not None:
                bases[p.vat_rate] = bases.get(p.vat_rate, Decimal("0")) + p.total_ht
        vat = tuple(VatAmount(rate, _cents(base), _cents(base * rate / 100)) for rate, base in sorted(bases.items()))
        total_vat = sum((v.amount for v in vat), Decimal("0.00"))
        total_ttc = total_ht + total_vat

    infos = tuple(
        f"Accord {a.supplier} en vigueur (remise de {_percent(a.discount_pct)} % sur l'achat) : "
        "non appliquée au prix client."
        for supplier in suppliers
        for a in agreements
        if a.supplier == supplier and agreement_in_force(a, today)
    )
    warnings = ([WARNING_NO_LINE] if not priced else []) + line_warnings + context_warnings + vat_warnings
    complete = bool(priced) and all(p.total_ht is not None and p.vat_rate is not None for p in priced)
    return PreQuoteResult(
        lines=tuple(priced), surcharges=tuple(s.code for s in applied), surcharge_pct=surcharge_pct,
        total_ht=total_ht, vat=vat, total_vat=total_vat, total_ttc=total_ttc, warnings=tuple(warnings),
        infos=infos, complete=complete,
    )

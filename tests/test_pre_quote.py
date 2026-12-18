"""Pre-quote pricing (step 11): specification of the rules. Prices, VAT and surcharges come from code, never the LLM.

Line price HT = quantity x (base sale price HT + install hours x hourly rate x (1 + sum of surcharges %)).
Values below are the referential's (2-Referentiels-Ateliers-Michel.xlsx), worked out by hand.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.domain.catalog import Agreement, Product, Surcharge
from app.domain.pre_quote import (
    CITY_CENTRE,
    FULL_REMOVAL,
    NO_LIFT,
    DraftLine,
    QuoteContext,
    VatAmount,
    price_pre_quote,
)

TODAY = date(2026, 12, 18)


def _product(ref, category, supplier, sale, hours, rate, perf):
    return Product(ref=ref, category=category, supplier=supplier, designation=f"Désignation {ref}", dimensions=None,
                   purchase_price_ht=None, margin_coef=None,
                   base_sale_price_ht=None if sale is None else Decimal(sale),
                   install_hours=None if hours is None else Decimal(hours),
                   hourly_rate_ht=None if rate is None else Decimal(rate),
                   perf_value=None if perf is None else Decimal(perf), perf_indicator=None, source=None)


PRODUCTS = [
    _product("KL-FEN-ALU-01", "Fenêtres Alu", "K-Line", "609.00", "2.5", "55.00", "1.30"),
    _product("PVC-FEN-CONF-04", "Fenêtres PVC", "Deceuninck", "435.00", "2.0", "55.00", "1.15"),
    _product("VR-ELEC-SOMFY-09", "Volets Roulants", "Somfy / Bubendorff", "710.50", "2.0", "55.00", "0.25"),
    _product("AGENC-DRESSING-10", "Agencement sur mesure", "Atelier Michel (Fabrication)", "2062.50", "7.0",
             "60.00", None),
    _product("BOIS-FEN-MELEZE-13", "Fenêtres Bois", "Millet Portes & Fenêtres", "902.80", "3.0", "55.00", "1.25"),
    _product("SANS-PRIX-99", "Fenêtres PVC", "Deceuninck", None, "2.0", "55.00", "1.15"),
]
SURCHARGES = [
    Surcharge(code=FULL_REMOVAL, label="Majoration Dépose Totale", condition=None,
              install_time_pct=Decimal("25.0"), mention=None, source=None),
    Surcharge(code=NO_LIFT, label="Majoration Étage sans Ascenseur", condition=None,
              install_time_pct=Decimal("15.0"), mention=None, source=None),
    Surcharge(code=CITY_CENTRE, label="Majoration Accès Hyper-Centre", condition=None,
              install_time_pct=Decimal("10.0"), mention=None, source=None),
]
AGREEMENTS = [
    Agreement("K-Line", True, Decimal("8"), date(2026, 12, 31)),
    Agreement("Deceuninck", True, Decimal("5"), date(2026, 12, 1)),
    Agreement("Millet Portes & Fenêtres", False, Decimal("0"), date(2026, 6, 30)),
]
HOME = QuoteContext(dwelling_over_2_years=True, usage="residential")


def _price(lines, context=HOME, products=PRODUCTS):
    return price_pre_quote(lines, context, products, SURCHARGES, AGREEMENTS, TODAY)


def _line(ref, quantity="1", description="ouvrage"):
    return DraftLine(description=description, ref=ref, quantity=None if quantity is None else Decimal(quantity))


# ---------- Line price ----------

def test_line_price_is_sale_price_plus_install_time_at_hourly_rate():
    result = _price([_line("KL-FEN-ALU-01", "2")])

    line = result.lines[0]
    assert line.position == 1
    assert line.designation == "Désignation KL-FEN-ALU-01"
    assert line.sale_price_ht == Decimal("609.00")
    assert line.install_hours == Decimal("2.5")
    assert line.install_ht == Decimal("137.50")
    assert line.unit_price_ht == Decimal("746.50")
    assert line.total_ht == Decimal("1493.00")
    assert result.total_ht == Decimal("1493.00")
    assert result.surcharges == ()


def test_surcharge_increases_install_time_only():
    result = _price([_line("KL-FEN-ALU-01", "2")], QuoteContext(True, "residential", floor_without_lift=True))

    line = result.lines[0]
    assert result.surcharges == (NO_LIFT,)
    assert result.surcharge_pct == Decimal("15.0")
    assert line.sale_price_ht == Decimal("609.00")
    assert line.install_hours == Decimal("2.875")
    assert line.install_ht == Decimal("158.13")  # 158,125 rounded half up
    assert line.unit_price_ht == Decimal("767.13")
    assert line.total_ht == Decimal("1534.26")


def test_surcharges_add_up_in_referential_order():
    context = QuoteContext(True, "residential", floor_without_lift=True, full_removal=True, city_centre=True)

    result = _price([_line("KL-FEN-ALU-01")], context)

    assert result.surcharges == (FULL_REMOVAL, NO_LIFT, CITY_CENTRE)
    assert result.surcharge_pct == Decimal("50.0")
    assert result.lines[0].install_hours == Decimal("3.75")
    assert result.lines[0].install_ht == Decimal("206.25")


# ---------- VAT ----------

def test_vat_comes_from_the_vat_rules_and_is_summed_by_rate():
    result = _price([_line("PVC-FEN-CONF-04"), _line("AGENC-DRESSING-10")])

    assert [(line.vat_rule, line.vat_rate) for line in result.lines] == [
        ("RGE-FEN-01", Decimal("5.5")), ("TVA-NEUF-AGENC-06", Decimal("20"))]
    assert result.lines[0].total_ht == Decimal("545.00")
    assert result.lines[1].total_ht == Decimal("2482.50")
    assert result.vat == (VatAmount(Decimal("5.5"), Decimal("545.00"), Decimal("29.98")),
                          VatAmount(Decimal("20"), Decimal("2482.50"), Decimal("496.50")))
    assert result.total_ht == Decimal("3027.50")
    assert result.total_vat == Decimal("526.48")
    assert result.total_ttc == Decimal("3553.98")
    assert result.complete is True


def test_professional_premises_pay_standard_vat():
    result = _price([_line("PVC-FEN-CONF-04")], QuoteContext(True, "professional"))

    assert result.lines[0].vat_rate == Decimal("20")
    assert result.total_ttc == Decimal("654.00")


def test_reduced_vat_warnings_are_listed_once():
    result = _price([_line("PVC-FEN-CONF-04"), _line("KL-FEN-ALU-01"), _line("VR-ELEC-SOMFY-09")])

    assert result.warnings == (
        "Facteur solaire Sw ≥ 0,3 non renseigné dans votre catalogue : à vérifier.",
        "Taux réduit : attestation TVA du client à obtenir avant facturation.",
    )


@pytest.mark.parametrize(("context", "warning"), [
    (QuoteContext(None, "residential"), "Âge du logement non précisé : TVA non calculée."),
    (QuoteContext(True, None), "Usage du local (habitation ou professionnel) non précisé : TVA non calculée."),
])
def test_unknown_context_leaves_vat_uncomputed(context, warning):
    result = _price([_line("PVC-FEN-CONF-04")], context)

    assert result.lines[0].total_ht == Decimal("545.00")
    assert result.lines[0].vat_rate is None
    assert result.vat == ()
    assert result.total_vat is None
    assert result.total_ttc is None
    assert result.warnings == (warning,)
    assert result.complete is False


def test_unknown_usage_is_refused():
    with pytest.raises(ValueError):
        QuoteContext(True, "commerce")


# ---------- Lines that cannot be priced ----------

def test_line_without_product_is_kept_and_flagged():
    result = _price([_line(None, "3", "fenêtre cintrée"), _line("PVC-FEN-CONF-04")])

    assert result.lines[0].ref is None
    assert result.lines[0].total_ht is None
    assert result.lines[0].vat_rate is None
    assert result.total_ht == Decimal("545.00")
    assert result.warnings[0] == "ligne 1 : aucun produit de votre catalogue ne correspond à « fenêtre cintrée »"
    assert result.complete is False


def test_unknown_reference_is_flagged():
    result = _price([_line("PVC-INVENTEE-99")])

    assert result.lines[0].total_ht is None
    assert result.warnings[0] == "ligne 1 : référence inconnue PVC-INVENTEE-99"


def test_missing_quantity_gives_no_price():
    result = _price([_line("VR-ELEC-SOMFY-09", None)])

    line = result.lines[0]
    assert line.unit_price_ht == Decimal("820.50")
    assert line.total_ht is None
    assert result.total_ht == Decimal("0.00")
    assert result.warnings[0] == "ligne 1 : quantité absente"
    assert result.complete is False


@pytest.mark.parametrize("quantity", ["0", "-2"])
def test_invalid_quantity_gives_no_price(quantity):
    result = _price([_line("PVC-FEN-CONF-04", quantity)])

    assert result.lines[0].total_ht is None
    assert result.warnings[0] == f"ligne 1 : quantité invalide ({quantity})"


def test_product_without_price_in_referential_is_flagged():
    result = _price([_line("SANS-PRIX-99")])

    assert result.lines[0].unit_price_ht is None
    assert result.lines[0].total_ht is None
    assert result.warnings[0] == "ligne 1 : prix ou temps de pose absent de votre catalogue pour SANS-PRIX-99"


def test_no_line_gives_an_empty_incomplete_pre_quote():
    result = _price([])

    assert result.lines == ()
    assert result.total_ht == Decimal("0.00")
    assert result.warnings == ("Aucun ouvrage reconnu dans la note.",)
    assert result.complete is False


# ---------- Supplier agreements: shown, never applied to the client price ----------

def test_agreements_in_force_are_shown_but_not_applied():
    result = _price([_line("KL-FEN-ALU-01"), _line("KL-FEN-ALU-01"), _line("BOIS-FEN-MELEZE-13")])

    assert result.lines[0].unit_price_ht == Decimal("746.50")
    assert result.infos == ("Accord K-Line en vigueur (remise de 8 % sur l'achat) : non appliquée au prix client.",)


def test_expired_agreement_is_not_shown():
    # Deceuninck's agreement ended on 01/12/2026.
    assert _price([_line("PVC-FEN-CONF-04")]).infos == ()

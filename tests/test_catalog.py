"""Specification of the conversion of referential rows into domain objects."""

from datetime import date
from decimal import Decimal

import pytest

from app.domain.catalog import (
    agreement_from_row,
    product_from_row,
    split_rules,
)

PRODUCT_ROW = {
    "Ref_Produit": "KL-FEN-ALU-01",
    "Categorie": "Fenêtres Alu",
    "Fournisseur": "K-Line",
    "Designation": "Fenêtre 2 vantaux ouvrant caché KL-AIR",
    "Dimensions_Standard": "115 x 100 cm",
    "Prix_Achat_HT": "420,00 €",
    "Coefficient_Marge": "1,45",
    "Prix_Vente_Base_HT": "609,00 €",
    "Temps_Pose_Heures": "2,5 h",
    "Taux_Horaire_Pose_HT": "55,00 €",
    "Coef_Uw_Thermique": "1,30",
    "Source_Catalogue": "Tarif K-Line 2025 p.42",
}


def _row(**overrides):
    return {**PRODUCT_ROW, **overrides}


def test_product_from_row_parses_values():
    product = product_from_row(PRODUCT_ROW)

    assert product.ref == "KL-FEN-ALU-01"
    assert product.category == "Fenêtres Alu"
    assert product.supplier == "K-Line"
    assert product.purchase_price_ht == Decimal("420.00")
    assert product.margin_coef == Decimal("1.45")
    assert product.base_sale_price_ht == Decimal("609.00")
    assert product.install_hours == Decimal("2.5")
    assert product.hourly_rate_ht == Decimal("55.00")
    assert product.perf_value == Decimal("1.30")
    assert product.perf_indicator == "Uw"
    assert product.source == "Tarif K-Line 2025 p.42"


@pytest.mark.parametrize(
    ("category", "perf", "indicator"),
    [
        ("Baies Vitrées", "1,40", "Uw"),
        ("Portes d'entrée", "1,10", "Ud"),
        ("Volets Roulants", "0,22", "DeltaR"),
    ],
)
def test_perf_indicator_depends_on_category(category, perf, indicator):
    product = product_from_row(_row(Categorie=category, Coef_Uw_Thermique=perf))

    assert product.perf_indicator == indicator


def test_furniture_product_has_no_thermal_performance():
    product = product_from_row(_row(Categorie="Agencement sur mesure", Coef_Uw_Thermique=None))

    assert product.perf_value is None
    assert product.perf_indicator is None


@pytest.mark.parametrize("ref", [None, "", "  "])
def test_product_from_row_rejects_missing_ref(ref):
    with pytest.raises(ValueError):
        product_from_row(_row(Ref_Produit=ref))


def test_product_from_row_rejects_unknown_category():
    with pytest.raises(ValueError):
        product_from_row(_row(Categorie="Escaliers"))


def test_agreement_from_row_reads_expired_agreement():
    agreement = agreement_from_row(
        {
            "Fournisseur": "Millet Portes & Fenêtres",
            "Accord_Actif": "Non",
            "Remise_Negociee_Pct": "0",
            "Date_Fin_Accord": "2026-06-30",
            "Note": "DONNÉES DE DÉMO",
        }
    )

    assert agreement.supplier == "Millet Portes & Fenêtres"
    assert agreement.active is False
    assert agreement.discount_pct == Decimal("0")
    assert agreement.end_date == date(2026, 6, 30)


def test_agreement_from_row_rejects_missing_supplier():
    with pytest.raises(ValueError):
        agreement_from_row(
            {
                "Fournisseur": "",
                "Accord_Actif": "Oui",
                "Remise_Negociee_Pct": "8",
                "Date_Fin_Accord": "2026-12-31",
            }
        )


RULE_ROWS = [
    {
        "Code_Regle": "RGE-FEN-01",
        "Categorie_Regle": "Eligibilité RGE Fenêtres",
        "Condition_Declenchement": "Remplacement fenêtres ...",
        "Seuil_Technique_Uw": "<= 1.30 W/m²K",
        "Taux_TVA_Applicable": "5,5%",
        "Majoration_Temps_Pose_Pct": "0,0%",
        "Mention_Obligatoire_Devis": "Fourniture et pose de fenêtres certifiées RGE ...",
        "Source_Reglementaire": "CGI Art. 278-0 bis A / CITE-MaPrimeRénov 2026",
    },
    {
        "Code_Regle": "TVA-RENO-STD-05",
        "Categorie_Regle": "TVA Rénovation Non-RGE",
        "Condition_Declenchement": "Travaux d'amélioration ...",
        "Seuil_Technique_Uw": "Non requis",
        "Taux_TVA_Applicable": "10,0%",
        "Majoration_Temps_Pose_Pct": "0,0%",
        "Mention_Obligatoire_Devis": "Travaux d'amélioration de l'habitat ...",
        "Source_Reglementaire": "CGI Art. 279-0 bis",
    },
    {
        "Code_Regle": "MAJ-CHNT-ACCES-08",
        "Categorie_Regle": "Majoration Étage sans Ascenseur",
        "Condition_Declenchement": "Chantier situé à partir du 2ème étage sans ascenseur ...",
        "Seuil_Technique_Uw": "N/A",
        "Taux_TVA_Applicable": "5,5%",
        "Majoration_Temps_Pose_Pct": "15,0%",
        "Mention_Obligatoire_Devis": "Supplément logistique ...",
        "Source_Reglementaire": "Conditions Générales FFB / CAPEB",
    },
]


def test_split_rules_separates_vat_rules_from_surcharges():
    vat_rules, surcharges = split_rules(RULE_ROWS)

    assert [rule.code for rule in vat_rules] == ["RGE-FEN-01", "TVA-RENO-STD-05"]
    assert vat_rules[0].rate == Decimal("5.5")
    assert vat_rules[0].source == "CGI Art. 278-0 bis A / CITE-MaPrimeRénov 2026"
    assert vat_rules[1].rate == Decimal("10.0")

    assert [surcharge.code for surcharge in surcharges] == ["MAJ-CHNT-ACCES-08"]
    assert surcharges[0].install_time_pct == Decimal("15.0")
    # The 5.5% printed on surcharge rows is not a VAT rule of its own.
    assert not hasattr(surcharges[0], "rate")


def test_split_rules_rejects_missing_code():
    with pytest.raises(ValueError):
        split_rules([{**RULE_ROWS[0], "Code_Regle": None}])

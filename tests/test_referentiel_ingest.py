import pytest

from app.domain.vat import RATES
from app.ingest.referentiel import (
    SHEET_AGREEMENTS,
    SHEET_PRODUCTS,
    SHEET_RULES,
    catalog_from_sheets,
)
from tests.test_catalog import PRODUCT_ROW

AGREEMENT_ROW = {
    "Fournisseur": "K-Line",
    "Accord_Actif": "Oui",
    "Remise_Negociee_Pct": "8",
    "Date_Fin_Accord": "2026-12-31",
}


def _rule_row(code, rate):
    return {"Code_Regle": code, "Taux_TVA_Applicable": f"{rate}%", "Majoration_Temps_Pose_Pct": "0%"}


def _sheets(**overrides):
    sheets = {
        SHEET_PRODUCTS: [PRODUCT_ROW],
        SHEET_AGREEMENTS: [AGREEMENT_ROW],
        SHEET_RULES: [_rule_row(code, rate) for code, rate in RATES.items()]
        + [{"Code_Regle": "MAJ-CHNT-DEPOSE-07", "Majoration_Temps_Pose_Pct": "25,0%"}],
    }
    sheets.update(overrides)
    return sheets


def test_catalog_from_sheets_builds_all_objects():
    catalog = catalog_from_sheets(_sheets())

    assert [product.ref for product in catalog.products] == ["KL-FEN-ALU-01"]
    assert [agreement.supplier for agreement in catalog.agreements] == ["K-Line"]
    assert {rule.code for rule in catalog.vat_rules} == set(RATES)
    assert [surcharge.code for surcharge in catalog.surcharges] == ["MAJ-CHNT-DEPOSE-07"]


def test_catalog_from_sheets_rejects_missing_sheet():
    sheets = _sheets()
    del sheets[SHEET_AGREEMENTS]

    with pytest.raises(ValueError):
        catalog_from_sheets(sheets)


def test_catalog_from_sheets_rejects_duplicate_product_ref():
    with pytest.raises(ValueError):
        catalog_from_sheets(_sheets(**{SHEET_PRODUCTS: [PRODUCT_ROW, PRODUCT_ROW]}))


def test_catalog_from_sheets_rejects_rate_differing_from_code():
    rules = [_rule_row(code, "7" if code == "TVA-RENO-STD-05" else rate) for code, rate in RATES.items()]

    with pytest.raises(ValueError):
        catalog_from_sheets(_sheets(**{SHEET_RULES: rules}))


def test_catalog_from_sheets_rejects_missing_rule():
    rules = [_rule_row(code, rate) for code, rate in RATES.items() if code != "RGE-VOLET-04"]

    with pytest.raises(ValueError):
        catalog_from_sheets(_sheets(**{SHEET_RULES: rules}))

"""Specification of the agent tools: they read the graph and apply domain code, never the LLM."""

import json
from datetime import date

import pytest

from app.agent.tools import AskContext, Toolbox
from tests.test_referentiel_api import PRODUCTS, FakeRepository

FULL_CONTEXT = AskContext(dwelling_over_2_years=True, usage="residential")
TODAY = date(2026, 12, 18)


def _toolbox(context=FULL_CONTEXT):
    return Toolbox(FakeRepository(), context, today=TODAY)


def test_definitions_describe_the_three_tools_without_context_parameters():
    definitions = _toolbox().definitions()

    names = [d["function"]["name"] for d in definitions]
    assert names == [
        "search_products",
        "get_product_vat",
        "list_agreements",
        "list_surcharges",
        "get_vat_rules",
    ]
    vat = next(d for d in definitions if d["function"]["name"] == "get_product_vat")
    # The site context comes from the request, so the LLM cannot invent it.
    assert set(vat["function"]["parameters"]["properties"]) == {"ref"}


def test_search_products_returns_products_and_catalog_sources():
    result = _toolbox().run("search_products", json.dumps({"query": "VR-"}))

    assert [p["ref"] for p in result.content["products"]] == ["VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"]
    assert {source.ref for source in result.sources} == {"VR-SOLAIRE-BUB-08", "VR-ELEC-SOMFY-09"}
    assert all(source.kind == "catalogue" for source in result.sources)


def test_get_product_vat_uses_request_context_and_cites_rule():
    result = _toolbox().run("get_product_vat", json.dumps({"ref": "VR-SOLAIRE-BUB-08"}))

    assert result.content["rate"] == 10.0
    assert result.content["rule_code"] == "TVA-RENO-STD-05"
    assert [(s.kind, s.ref, s.label) for s in result.sources] == [
        ("regle_tva", "TVA-RENO-STD-05", "Source TVA-RENO-STD-05")
    ]
    assert any("attestation" in warning.lower() for warning in result.warnings)
    assert result.missing_context == ()


def test_vat_and_rule_sources_carry_the_verbatim_mention():
    vat = _toolbox().run("get_product_vat", json.dumps({"ref": "VR-SOLAIRE-BUB-08"}))
    rules = _toolbox().run("get_vat_rules", json.dumps({"code": "RGE-VOLET-04"}))

    assert vat.sources[0].detail == "Mention TVA-RENO-STD-05"
    assert rules.sources[0].detail == "Mention RGE-VOLET-04"


@pytest.mark.parametrize(
    ("context", "missing"),
    [
        (AskContext(dwelling_over_2_years=None, usage="residential"), ("dwelling_over_2_years",)),
        (AskContext(dwelling_over_2_years=True, usage=None), ("usage",)),
        (AskContext(dwelling_over_2_years=None, usage=None), ("dwelling_over_2_years", "usage")),
    ],
)
def test_get_product_vat_reports_missing_context_instead_of_guessing(context, missing):
    result = _toolbox(context).run("get_product_vat", json.dumps({"ref": "VR-SOLAIRE-BUB-08"}))

    assert result.missing_context == missing
    assert "rate" not in result.content
    assert result.sources == ()


def test_get_product_vat_unknown_product_is_an_error_for_the_llm():
    result = _toolbox().run("get_product_vat", json.dumps({"ref": "INCONNU"}))

    assert "error" in result.content
    assert result.sources == ()


def test_list_agreements_defaults_to_today_and_cites_agreements():
    result = _toolbox().run("list_agreements", "{}")

    assert {a["supplier"]: a["in_force"] for a in result.content["agreements"]} == {
        "K-Line": True,
        "Millet Portes & Fenêtres": False,
    }
    assert {source.ref for source in result.sources} == {"K-Line", "Millet Portes & Fenêtres"}
    assert all(source.kind == "accord" for source in result.sources)


def test_list_agreements_accepts_explicit_date():
    result = _toolbox().run("list_agreements", json.dumps({"date": "2027-01-01"}))

    assert not any(a["in_force"] for a in result.content["agreements"])


def test_list_surcharges_cites_each_surcharge():
    result = _toolbox().run("list_surcharges", "{}")

    assert [s["code"] for s in result.content["surcharges"]] == ["MAJ-CHNT-ACCES-08", "MAJ-CHNT-DEPOSE-07"]
    assert [(s.kind, s.ref, s.label) for s in result.sources] == [
        ("majoration", "MAJ-CHNT-ACCES-08", "Conditions Générales FFB / CAPEB"),
        ("majoration", "MAJ-CHNT-DEPOSE-07", "DTU 36.5"),
    ]
    assert all("extra_hours" not in s for s in result.content["surcharges"])


def test_list_surcharges_computes_extra_hours_for_a_product():
    # VR-SOLAIRE-BUB-08: 1.5 h of installation. 15 % -> 0.225 h, rounded half up to 0.23.
    result = _toolbox().run("list_surcharges", json.dumps({"ref": "VR-SOLAIRE-BUB-08"}))

    extra = {s["code"]: s["extra_hours"] for s in result.content["surcharges"]}
    assert extra == {"MAJ-CHNT-ACCES-08": 0.23, "MAJ-CHNT-DEPOSE-07": 0.38}
    assert result.content["product"] == {"ref": "VR-SOLAIRE-BUB-08", "install_hours": 1.5}
    assert ("catalogue", "VR-SOLAIRE-BUB-08") in [(s.kind, s.ref) for s in result.sources]


def test_list_surcharges_unknown_product_is_an_error():
    result = _toolbox().run("list_surcharges", json.dumps({"ref": "INCONNU"}))

    assert "error" in result.content
    assert result.sources == ()


def test_get_vat_rules_returns_rules_with_mentions_and_sources():
    result = _toolbox().run("get_vat_rules", "{}")

    codes = [rule["code"] for rule in result.content["rules"]]
    assert codes == ["RGE-VOLET-04", "TVA-RENO-STD-05", "TVA-NEUF-AGENC-06"]
    assert result.content["rules"][0]["mention"] == "Mention RGE-VOLET-04"
    assert {(s.kind, s.ref) for s in result.sources} == {("regle_tva", code) for code in codes}


def test_get_vat_rules_filters_by_code_case_insensitively():
    result = _toolbox().run("get_vat_rules", json.dumps({"code": "rge-volet-04"}))

    assert [rule["code"] for rule in result.content["rules"]] == ["RGE-VOLET-04"]
    assert [s.ref for s in result.sources] == ["RGE-VOLET-04"]


@pytest.mark.parametrize("args", [{"code": ""}, {"code": "  "}, {"code": None}])
def test_get_vat_rules_blank_code_means_all_rules(args):
    result = _toolbox().run("get_vat_rules", json.dumps(args))

    assert len(result.content["rules"]) == 3


def test_list_surcharges_blank_ref_means_no_product():
    result = _toolbox().run("list_surcharges", json.dumps({"ref": ""}))

    assert "product" not in result.content
    assert len(result.content["surcharges"]) == 2


def test_search_cites_only_best_matching_products():
    class ScoredRepository(FakeRepository):
        def search_products(self, query, limit):
            return [
                {**PRODUCTS[0], "match_score": 4},
                {**PRODUCTS[1], "match_score": 3},
            ]

    result = Toolbox(ScoredRepository(), FULL_CONTEXT, today=TODAY).run(
        "search_products", json.dumps({"query": "volet roulant solaire bubendorff"})
    )

    assert len(result.content["products"]) == 2
    assert [s.ref for s in result.sources] == ["VR-SOLAIRE-BUB-08"]


def test_get_vat_rules_unknown_code_is_an_error():
    result = _toolbox().run("get_vat_rules", json.dumps({"code": "RGE-ESCALIER-99"}))

    assert "error" in result.content
    assert result.sources == ()


@pytest.mark.parametrize(
    ("name", "raw_args"),
    [
        ("list_surcharges", json.dumps({"ref": 42})),
        ("get_vat_rules", json.dumps({"code": ["RGE-FEN-01"]})),
        ("search_products", "[1, 2]"),
        ("get_product_vat", "not json"),
        ("get_product_vat", "{}"),
        ("get_product_vat", json.dumps({"ref": 42})),
        ("search_products", json.dumps({"query": "x" * 101})),
        ("list_agreements", json.dumps({"date": "31/12/2026"})),
        ("delete_everything", "{}"),
    ],
)
def test_invalid_calls_return_an_error_instead_of_raising(name, raw_args):
    result = _toolbox().run(name, raw_args)

    assert "error" in result.content
    assert result.sources == ()

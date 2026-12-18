"""Specification of the applicable VAT rate (deterministic, never computed by the LLM)."""

from decimal import Decimal

import pytest

from app.domain.vat import SiteContext, vat_for

OLD_HOME = SiteContext(dwelling_over_2_years=True, usage="residential")


@pytest.mark.parametrize(
    ("category", "perf", "rule_code", "rate"),
    [
        ("Fenêtres Alu", "1.30", "RGE-FEN-01", "5.5"),
        ("Fenêtres PVC", "1.15", "RGE-FEN-01", "5.5"),
        ("Fenêtres Bois", "1.31", "TVA-RENO-STD-05", "10"),
        ("Baies Vitrées", "1.40", "RGE-BAIE-02", "5.5"),
        ("Baies Vitrées", "1.41", "TVA-RENO-STD-05", "10"),
        ("Portes d'entrée", "1.10", "RGE-PORTE-03", "5.5"),
        ("Portes d'entrée", "1.41", "TVA-RENO-STD-05", "10"),
        ("Volets Roulants", "0.25", "RGE-VOLET-04", "5.5"),
        # Delta R must be strictly greater than 0.22: VR-SOLAIRE-BUB-08 is not eligible.
        ("Volets Roulants", "0.22", "TVA-RENO-STD-05", "10"),
    ],
)
def test_renovation_rate_depends_on_thermal_threshold(category, perf, rule_code, rate):
    decision = vat_for(category, Decimal(perf), OLD_HOME)

    assert decision.rule_code == rule_code
    assert decision.rate == Decimal(rate)


def test_furniture_is_always_standard_rate():
    decision = vat_for("Agencement sur mesure", None, OLD_HOME)

    assert decision.rule_code == "TVA-NEUF-AGENC-06"
    assert decision.rate == Decimal("20")


def test_new_dwelling_is_standard_rate():
    context = SiteContext(dwelling_over_2_years=False, usage="residential")

    decision = vat_for("Fenêtres Alu", Decimal("1.30"), context)

    assert decision.rule_code == "TVA-NEUF-AGENC-06"
    assert decision.rate == Decimal("20")


def test_professional_premises_are_standard_rate():
    context = SiteContext(dwelling_over_2_years=True, usage="professional")

    decision = vat_for("Portes d'entrée", Decimal("1.10"), context)

    assert decision.rule_code == "TVA-NEUF-AGENC-06"
    assert decision.rate == Decimal("20")


def test_missing_performance_falls_back_to_intermediate_rate_with_warning():
    decision = vat_for("Fenêtres PVC", None, OLD_HOME)

    assert decision.rule_code == "TVA-RENO-STD-05"
    assert decision.rate == Decimal("10")
    assert any("performance" in warning.lower() for warning in decision.warnings)


def test_window_rule_warns_that_sw_is_unknown():
    decision = vat_for("Fenêtres Alu", Decimal("1.30"), OLD_HOME)

    assert any("Sw" in warning for warning in decision.warnings)


@pytest.mark.parametrize(
    ("category", "perf"),
    [("Fenêtres Alu", "1.30"), ("Fenêtres Bois", "1.31")],
)
def test_reduced_rates_require_client_certificate(category, perf):
    decision = vat_for(category, Decimal(perf), OLD_HOME)

    assert any("attestation" in warning.lower() for warning in decision.warnings)


def test_standard_rate_needs_no_client_certificate():
    decision = vat_for("Agencement sur mesure", None, OLD_HOME)

    assert not any("attestation" in warning.lower() for warning in decision.warnings)


def test_unknown_category_is_rejected():
    with pytest.raises(ValueError):
        vat_for("Escaliers", Decimal("1.0"), OLD_HOME)


def test_unknown_usage_is_rejected():
    with pytest.raises(ValueError):
        SiteContext(dwelling_over_2_years=True, usage="hangar")

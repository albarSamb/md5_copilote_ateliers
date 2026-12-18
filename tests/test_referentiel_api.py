"""Referential routes, tested with an in-memory repository double (no Neo4j)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from app.main import api, app
from app.routers.referentiel import get_catalog_repository

client = TestClient(app)


def _product(ref, category, perf_value, perf_indicator, supplier="Bubendorff"):
    return {
        "ref": ref,
        "designation": f"Produit {ref}",
        "dimensions": "120 x 120 cm",
        "category": category,
        "supplier": supplier,
        "purchase_price_ht": 360.0,
        "margin_coef": 1.45,
        "base_sale_price_ht": 522.0,
        "install_hours": 1.5,
        "hourly_rate_ht": 55.0,
        "perf_value": perf_value,
        "perf_indicator": perf_indicator,
        "source": "Tarif test",
    }


PRODUCTS = [
    _product("VR-SOLAIRE-BUB-08", "Volets Roulants", 0.22, "DeltaR"),
    _product("VR-ELEC-SOMFY-09", "Volets Roulants", 0.25, "DeltaR"),
    _product("AGENC-DRESSING-10", "Agencement sur mesure", None, None, "Atelier Michel (Fabrication)"),
]
RULES = {
    code: {
        "code": code,
        "label": f"Libellé {code}",
        "condition": f"Condition {code}",
        "threshold": threshold,
        "rate": rate,
        "mention": f"Mention {code}",
        "source": f"Source {code}",
        "categories": categories,
    }
    for code, rate, threshold, categories in [
        ("RGE-VOLET-04", 5.5, "Delta R > 0.22 m²K/W", ["Volets Roulants"]),
        ("TVA-RENO-STD-05", 10.0, "Non requis", []),
        ("TVA-NEUF-AGENC-06", 20.0, "Non applicable", ["Agencement sur mesure"]),
    ]
}
SURCHARGES = [
    {
        "code": "MAJ-CHNT-ACCES-08",
        "label": "Majoration Étage sans Ascenseur",
        "condition": "Chantier à partir du 2ème étage sans ascenseur",
        "install_time_pct": 15.0,
        "mention": "Supplément logistique (+15% temps MO)",
        "source": "Conditions Générales FFB / CAPEB",
    },
    {
        "code": "MAJ-CHNT-DEPOSE-07",
        "label": "Majoration Dépose Totale",
        "condition": "Dépose intégrale de l'ancien dormant",
        "install_time_pct": 25.0,
        "mention": "Dépose complète (+25% temps MO)",
        "source": "DTU 36.5",
    },
]
AGREEMENTS = [
    {"supplier": "K-Line", "active": True, "discount_pct": 8.0, "end_date": date(2026, 12, 31)},
    {"supplier": "Millet Portes & Fenêtres", "active": False, "discount_pct": 0.0, "end_date": date(2026, 6, 30)},
]


class FakeRepository:
    def __init__(self, rules=RULES):
        self.rules = rules
        self.search_calls = []

    def search_products(self, query, limit):
        self.search_calls.append((query, limit))
        matches = [p for p in PRODUCTS if query.lower() in p["ref"].lower()]
        return matches[:limit]

    def get_product(self, ref):
        return next((p for p in PRODUCTS if p["ref"].upper() == ref.upper()), None)

    def get_vat_rule(self, code):
        return self.rules.get(code)

    def list_agreements(self):
        return AGREEMENTS

    def list_vat_rules(self):
        return list(self.rules.values())

    def list_surcharges(self):
        return SURCHARGES


class DownRepository:
    def __getattr__(self, name):
        def fail(*args):
            raise ServiceUnavailable("Aura paused")

        return fail


@pytest.fixture
def repository():
    fake = FakeRepository()
    api.dependency_overrides[get_catalog_repository] = lambda: fake
    yield fake
    api.dependency_overrides.clear()


def test_search_products_filters_and_passes_limit(repository):
    response = client.get("/api/referentiel/produits", params={"q": "VR-", "limit": 1})

    assert response.status_code == 200
    assert [p["ref"] for p in response.json()] == ["VR-SOLAIRE-BUB-08"]
    assert repository.search_calls == [("VR-", 1)]


@pytest.mark.parametrize("params", [{"q": "x" * 101}, {"limit": 0}, {"limit": 51}])
def test_search_products_rejects_invalid_parameters(repository, params):
    response = client.get("/api/referentiel/produits", params=params)

    assert response.status_code == 422


def test_get_product_returns_product(repository):
    response = client.get("/api/referentiel/produits/vr-elec-somfy-09")

    assert response.status_code == 200
    assert response.json()["ref"] == "VR-ELEC-SOMFY-09"
    assert response.json()["perf_indicator"] == "DeltaR"


def test_get_product_unknown_is_json_404(repository):
    response = client.get("/api/referentiel/produits/INCONNU")

    assert response.status_code == 404
    assert response.json() == {"detail": "Produit introuvable"}


def test_vat_shutter_at_threshold_is_intermediate_rate_with_source(repository):
    response = client.get(
        "/api/referentiel/produits/VR-SOLAIRE-BUB-08/tva",
        params={"dwelling_over_2_years": True, "usage": "residential"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["rate"] == 10.0
    assert body["rule_code"] == "TVA-RENO-STD-05"
    assert body["source"] == "Source TVA-RENO-STD-05"
    assert body["mention"] == "Mention TVA-RENO-STD-05"
    assert any("attestation" in warning.lower() for warning in body["warnings"])


def test_vat_eligible_shutter_is_reduced_rate(repository):
    response = client.get(
        "/api/referentiel/produits/VR-ELEC-SOMFY-09/tva",
        params={"dwelling_over_2_years": True, "usage": "residential"},
    )

    assert response.json()["rate"] == 5.5
    assert response.json()["rule_code"] == "RGE-VOLET-04"


def test_vat_furniture_is_standard_rate(repository):
    response = client.get(
        "/api/referentiel/produits/AGENC-DRESSING-10/tva",
        params={"dwelling_over_2_years": True, "usage": "residential"},
    )

    assert response.json()["rate"] == 20.0
    assert response.json()["warnings"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"dwelling_over_2_years": True, "usage": "hangar"},
        {"usage": "residential"},
        {"dwelling_over_2_years": "peut-être", "usage": "residential"},
    ],
)
def test_vat_rejects_invalid_context(repository, params):
    response = client.get("/api/referentiel/produits/VR-ELEC-SOMFY-09/tva", params=params)

    assert response.status_code == 422


def test_vat_unknown_product_is_404(repository):
    response = client.get(
        "/api/referentiel/produits/INCONNU/tva",
        params={"dwelling_over_2_years": True, "usage": "residential"},
    )

    assert response.status_code == 404


def test_vat_rule_missing_from_graph_is_503():
    api.dependency_overrides[get_catalog_repository] = lambda: FakeRepository(rules={})
    try:
        response = client.get(
            "/api/referentiel/produits/VR-ELEC-SOMFY-09/tva",
            params={"dwelling_over_2_years": True, "usage": "residential"},
        )
    finally:
        api.dependency_overrides.clear()

    assert response.status_code == 503


def test_agreements_flag_validity_at_given_date(repository):
    response = client.get("/api/referentiel/accords", params={"date": "2026-12-18"})

    assert response.status_code == 200
    assert {a["supplier"]: a["in_force"] for a in response.json()} == {
        "K-Line": True,
        "Millet Portes & Fenêtres": False,
    }


def test_agreements_expire_after_end_date(repository):
    response = client.get("/api/referentiel/accords", params={"date": "2027-01-01"})

    assert not any(a["in_force"] for a in response.json())


def test_agreements_reject_invalid_date(repository):
    response = client.get("/api/referentiel/accords", params={"date": "31/12/2026"})

    assert response.status_code == 422


def test_graph_unavailable_is_503():
    api.dependency_overrides[get_catalog_repository] = lambda: DownRepository()
    try:
        response = client.get("/api/referentiel/produits")
    finally:
        api.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Neo4j indisponible"}

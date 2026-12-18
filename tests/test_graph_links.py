"""Step 12a: turning Postgres rows into graph nodes and links. Pure functions, fictive rows."""

from datetime import date
from decimal import Decimal

import pytest

from app.domain.graph_links import ARTICLE_TO_PRODUCT, build_links, distributor_of, unknown_products


def _tariff(ref, designation="Article", price="100.00", supplier="KPRO"):
    return {"ref": ref, "designation": designation, "prix_achat_ht": Decimal(price), "fournisseur": supplier}


def _pose(client="dupont", name="Dupont", city="Angers", ref="FEN-PVC-2V", planned="4.00", actual=None):
    return {
        "client_cle": client,
        "client_nom": name,
        "ville": city,
        "ref_tarif": ref,
        "heures_prevues": Decimal(planned),
        "heures_reelles": None if actual is None else Decimal(actual),
    }


def _build(**rows):
    defaults = {
        "clients": [],
        "quotes": [],
        "quote_lines": [],
        "tariffs": [],
        "poses": [],
        "invoices": [],
        "invoice_lines": [],
    }
    return build_links(**{**defaults, **rows})


# ---------- Correspondence between Bruno's articles and catalogue products ----------


def test_article_to_product_is_the_validated_table():
    # Validated with Bruno: FEN-ALU-1V and VB-BOIS have no catalogue product.
    assert ARTICLE_TO_PRODUCT == {
        "FEN-PVC-2V": "PVC-FEN-CONF-04",
        "PF-PVC": "PVC-PORTE-FEN-05",
        "BAIE-ALU-240": "KL-BAIE-ALU-02",
        "PE-ALU": "KL-PORTE-ALU-03",
        "VR-ELEC": "VR-ELEC-SOMFY-09",
        "FEN-BOIS-2V": "BOIS-FEN-CHENE-06",
    }


def test_unknown_products_lists_targets_missing_from_catalogue():
    mapping = {"A": "P1", "B": "P2", "C": "P3"}

    assert unknown_products(mapping, ["P2"]) == ["P1", "P3"]


def test_unknown_products_is_empty_when_catalogue_has_all_targets():
    assert unknown_products({"A": "P1"}, ["P1", "P9"]) == []


def test_unknown_products_with_empty_catalogue_lists_every_target():
    assert unknown_products({"A": "P1"}, []) == ["P1"]


# ---------- Distributor names ----------


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("FENÊTRALU SAS", "FenêtrAlu"),
        ("KPRO Menuiseries", "KPRO"),
        ("MENUIZ'OUEST", "Menuiz'Ouest"),
        ("FenêtrAlu", "FenêtrAlu"),
    ],
)
def test_distributor_of_recognizes_the_three_distributors(printed, expected):
    assert distributor_of(printed) == expected


@pytest.mark.parametrize("printed", [None, "", "   ", "Leroy Merlin"])
def test_distributor_of_unknown_or_empty_is_none(printed):
    assert distributor_of(printed) is None


# ---------- Whole build ----------


def test_empty_rows_give_an_empty_graph():
    links = _build()

    assert links.clients == []
    assert links.quotes == []
    assert links.quote_articles == []
    assert links.articles == []
    assert links.sites == []
    assert links.site_articles == []
    assert links.invoices == []
    assert links.invoice_articles == []
    assert links.skipped == []


def test_articles_carry_distributor_price_as_float_and_catalogue_product():
    links = _build(
        tariffs=[
            _tariff("FEN-PVC-2V", "Fenêtre PVC 2 vantaux", "379.44", "FenêtrAlu"),
            _tariff("VB-BOIS", "Volet battant bois", "235.60", "KPRO"),
        ]
    )

    assert links.articles == [
        {
            "ref": "FEN-PVC-2V",
            "designation": "Fenêtre PVC 2 vantaux",
            "purchase_price_ht": 379.44,
            "distributor": "FenêtrAlu",
            "product_ref": "PVC-FEN-CONF-04",
        },
        {
            "ref": "VB-BOIS",
            "designation": "Volet battant bois",
            "purchase_price_ht": 235.6,
            "distributor": "KPRO",
            "product_ref": None,
        },
    ]


def test_article_without_price_or_distributor_keeps_none():
    links = _build(tariffs=[{"ref": "PE-ALU", "designation": None, "prix_achat_ht": None, "fournisseur": None}])

    assert links.articles == [
        {
            "ref": "PE-ALU",
            "designation": None,
            "purchase_price_ht": None,
            "distributor": None,
            "product_ref": "KL-PORTE-ALU-03",
        }
    ]


def test_clients_and_quotes_become_rows_with_floats_and_dates():
    links = _build(
        clients=[{"cle": "mairie-tierce", "nom": "Mairie de Tiercé", "type": "collectivite"}],
        quotes=[
            {
                "numero": "D2026-004",
                "client_cle": "mairie-tierce",
                "date_devis": date(2026, 2, 3),
                "montant_ht": Decimal("4250.50"),
                "statut": "signe",
            },
            {"numero": "D2026-005", "client_cle": "mairie-tierce", "date_devis": None, "montant_ht": None, "statut": None},
        ],
    )

    assert links.clients == [{"key": "mairie-tierce", "name": "Mairie de Tiercé", "type": "collectivite"}]
    assert links.quotes == [
        {"number": "D2026-004", "client_key": "mairie-tierce", "date": date(2026, 2, 3), "amount_ht": 4250.5, "status": "signe"},
        {"number": "D2026-005", "client_key": "mairie-tierce", "date": None, "amount_ht": None, "status": None},
    ]


def test_quote_lines_are_counted_per_article():
    links = _build(
        tariffs=[_tariff("FEN-PVC-2V"), _tariff("VR-ELEC")],
        quote_lines=[
            {"numero": "D2026-001", "position": 1, "ref_tarif": "FEN-PVC-2V"},
            {"numero": "D2026-001", "position": 2, "ref_tarif": "FEN-PVC-2V"},
            {"numero": "D2026-001", "position": 3, "ref_tarif": "VR-ELEC"},
            {"numero": "D2026-002", "position": 1, "ref_tarif": "VR-ELEC"},
        ],
    )

    assert links.quote_articles == [
        {"number": "D2026-001", "ref": "FEN-PVC-2V", "lines": 2},
        {"number": "D2026-001", "ref": "VR-ELEC", "lines": 1},
        {"number": "D2026-002", "ref": "VR-ELEC", "lines": 1},
    ]


def test_quote_line_with_unknown_or_missing_article_is_skipped_and_reported():
    links = _build(
        tariffs=[_tariff("FEN-PVC-2V")],
        quote_lines=[
            {"numero": "D2026-001", "position": 1, "ref_tarif": "FEN-PVC-2V"},
            {"numero": "D2026-001", "position": 2, "ref_tarif": "XXX-INCONNU"},
            {"numero": "D2026-001", "position": 3, "ref_tarif": None},
        ],
    )

    assert links.quote_articles == [{"number": "D2026-001", "ref": "FEN-PVC-2V", "lines": 1}]
    assert len(links.skipped) == 2
    assert any("D2026-001" in message and "XXX-INCONNU" in message for message in links.skipped)


def test_poses_are_grouped_into_one_site_per_client_and_city():
    links = _build(
        clients=[{"cle": "dupont", "nom": "Dupont", "type": "particulier"}],
        tariffs=[_tariff("FEN-PVC-2V"), _tariff("VR-ELEC")],
        poses=[
            _pose(city="Angers", ref="FEN-PVC-2V", planned="4.00", actual="5.50"),
            _pose(city="Angers", ref="FEN-PVC-2V", planned="3.00", actual=None),
            _pose(city="Angers", ref="VR-ELEC", planned="2.00", actual="2.00"),
            _pose(city="Tiercé", ref="FEN-PVC-2V", planned="4.00", actual="4.00"),
        ],
    )

    assert links.sites == [
        {"key": "dupont|Angers", "client_key": "dupont", "city": "Angers"},
        {"key": "dupont|Tiercé", "client_key": "dupont", "city": "Tiercé"},
    ]
    # Overrun is measured only on poses whose real hours are known.
    assert links.site_articles == [
        {"site_key": "dupont|Angers", "ref": "FEN-PVC-2V", "poses": 2, "planned_hours": 7.0,
         "measured_planned_hours": 4.0, "actual_hours": 5.5},
        {"site_key": "dupont|Angers", "ref": "VR-ELEC", "poses": 1, "planned_hours": 2.0,
         "measured_planned_hours": 2.0, "actual_hours": 2.0},
        {"site_key": "dupont|Tiercé", "ref": "FEN-PVC-2V", "poses": 1, "planned_hours": 4.0,
         "measured_planned_hours": 4.0, "actual_hours": 4.0},
    ]


def test_site_with_no_real_hours_has_none_actual_hours():
    links = _build(
        clients=[{"cle": "dupont", "nom": "Dupont", "type": "particulier"}],
        tariffs=[_tariff("FEN-PVC-2V")],
        poses=[_pose(actual=None)],
    )

    assert links.site_articles[0]["measured_planned_hours"] == 0.0
    assert links.site_articles[0]["actual_hours"] is None


def test_pose_without_city_gives_a_site_without_city():
    links = _build(
        clients=[{"cle": "dupont", "nom": "Dupont", "type": "particulier"}],
        tariffs=[_tariff("FEN-PVC-2V")],
        poses=[_pose(city=None)],
    )

    assert links.sites == [{"key": "dupont|", "client_key": "dupont", "city": None}]


def test_pose_for_a_client_without_quote_creates_the_client_from_the_planning():
    links = _build(
        clients=[{"cle": "dupont", "nom": "Dupont", "type": "particulier"}],
        tariffs=[_tariff("FEN-PVC-2V")],
        poses=[_pose(client="martin", name="Martin")],
    )

    assert {"key": "martin", "name": "Martin", "type": None} in links.clients
    assert len(links.clients) == 2


def test_pose_with_unknown_article_keeps_the_site_but_not_the_link():
    links = _build(
        clients=[{"cle": "dupont", "nom": "Dupont", "type": "particulier"}],
        tariffs=[_tariff("FEN-PVC-2V")],
        poses=[_pose(ref="XXX-INCONNU")],
    )

    assert links.sites == [{"key": "dupont|Angers", "client_key": "dupont", "city": "Angers"}]
    assert links.site_articles == []
    assert any("XXX-INCONNU" in message for message in links.skipped)


def test_invoices_get_their_distributor_and_lines_per_article():
    links = _build(
        tariffs=[_tariff("FEN-PVC-2V", supplier="FenêtrAlu"), _tariff("VR-ELEC", supplier="FenêtrAlu")],
        invoices=[
            {
                "fichier": "facture_01.jpg",
                "fournisseur": "FENÊTRALU SAS",
                "numero": "FA-1204",
                "date_facture": date(2026, 3, 2),
                "total_ht": Decimal("1890.00"),
            }
        ],
        invoice_lines=[
            {"fichier": "facture_01.jpg", "ref_tarif": "FEN-PVC-2V", "quantite": Decimal("2"),
             "prix_unitaire_ht": Decimal("395.00"), "ecart_pct": Decimal("4.1")},
            {"fichier": "facture_01.jpg", "ref_tarif": "FEN-PVC-2V", "quantite": Decimal("1"),
             "prix_unitaire_ht": Decimal("410.00"), "ecart_pct": Decimal("8.1")},
            {"fichier": "facture_01.jpg", "ref_tarif": "VR-ELEC", "quantite": Decimal("3"),
             "prix_unitaire_ht": Decimal("306.90"), "ecart_pct": Decimal("0.0")},
        ],
    )

    assert links.invoices == [
        {"file": "facture_01.jpg", "distributor": "FenêtrAlu", "number": "FA-1204",
         "date": date(2026, 3, 2), "total_ht": 1890.0}
    ]
    # Several lines of one article: quantities add up, the worst gap is kept.
    assert links.invoice_articles == [
        {"file": "facture_01.jpg", "ref": "FEN-PVC-2V", "quantity": 3.0, "max_unit_price_ht": 410.0, "max_gap_pct": 8.1},
        {"file": "facture_01.jpg", "ref": "VR-ELEC", "quantity": 3.0, "max_unit_price_ht": 306.9, "max_gap_pct": 0.0},
    ]


def test_invoice_line_without_gap_keeps_none():
    links = _build(
        tariffs=[_tariff("PE-ALU")],
        invoices=[{"fichier": "f.jpg", "fournisseur": "KPRO Menuiseries", "numero": None, "date_facture": None, "total_ht": None}],
        invoice_lines=[{"fichier": "f.jpg", "ref_tarif": "PE-ALU", "quantite": None, "prix_unitaire_ht": None, "ecart_pct": None}],
    )

    assert links.invoice_articles == [
        {"file": "f.jpg", "ref": "PE-ALU", "quantity": None, "max_unit_price_ht": None, "max_gap_pct": None}
    ]


def test_invoice_from_unknown_distributor_is_kept_without_distributor_and_reported():
    links = _build(
        invoices=[{"fichier": "f.jpg", "fournisseur": "Leroy Merlin", "numero": "X1", "date_facture": None, "total_ht": None}],
    )

    assert links.invoices[0]["distributor"] is None
    assert any("f.jpg" in message and "Leroy Merlin" in message for message in links.skipped)


def test_invoice_line_with_unknown_article_is_skipped_and_reported():
    links = _build(
        tariffs=[_tariff("PE-ALU")],
        invoices=[{"fichier": "f.jpg", "fournisseur": "KPRO", "numero": None, "date_facture": None, "total_ht": None}],
        invoice_lines=[{"fichier": "f.jpg", "ref_tarif": None, "quantite": Decimal("1"),
                        "prix_unitaire_ht": Decimal("10"), "ecart_pct": None}],
    )

    assert links.invoice_articles == []
    assert any("f.jpg" in message for message in links.skipped)

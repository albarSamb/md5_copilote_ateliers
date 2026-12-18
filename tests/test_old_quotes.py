"""Old PDF quotes (step 10): specification of the checks.

Printed quotes must be right to the cent (no tolerance). Unit prices are compared with the sale prices of
Bruno's tariffs. The quote number is matched with the tracker only by its canonical form (D2026-NNN).
"""

from decimal import Decimal

import pytest

from app.domain.old_quotes import (
    OldQuote,
    OldQuoteLine,
    TrackedQuote,
    check_old_quote,
)
from app.domain.quotes import Tariff


def _tariff(ref, designation, sale):
    return Tariff(ref=ref, designation=designation, purchase_price_ht=None, sale_price=Decimal(sale),
                  sale_price_approx=False, supplier=None, supplier_source=None, update_source=None)


TARIFFS = [
    _tariff("FEN-PVC-2V", "Fenêtre PVC 2 vantaux", "612"),
    _tariff("FEN-ALU-1V", "Fenêtre alu 1 vantail", "540"),
    _tariff("PF-PVC", "Porte-fenêtre PVC", "890"),
    _tariff("PE-ALU", "Porte d'entrée alu", "2150"),
    _tariff("VR-ELEC", "Volet roulant électrique", "495"),
    _tariff("VB-BOIS", "Volet battant bois", "380"),
    _tariff("FEN-BOIS-2V", "Fenêtre bois 2 vantaux", "780"),
]
TRACKED = [
    TrackedQuote(number="D2026-018", client="Mme Pasquier", amount_ht=Decimal("10610"), vat_rate=Decimal("20")),
    TrackedQuote(number="D2026-120", client="Mme Nguyen", amount_ht=Decimal("8322"), vat_rate=Decimal("10")),
    TrackedQuote(number="D2026-121", client="Mme Nguyen", amount_ht=Decimal("7122"), vat_rate=Decimal("10")),
]


def _line(quantity, label, amount):
    return OldQuoteLine(quantity=None if quantity is None else Decimal(quantity), label=label,
                        amount_ht=None if amount is None else Decimal(amount))


def _quote(**changes):
    base = dict(
        file_name="devis_Nguyen_1", number="D2026-120", client="Mme Nguyen", city="Brissac",
        lines=(_line("1", "Fenêtre bois 2 vantaux", "780.00"), _line("6", "Fenêtre PVC 2 vantaux", "3672.00"),
               _line("3", "Porte-fenêtre PVC", "2670.00")),
        install_label="Pose et dépose", install_amount=Decimal("1200"),
        total_ht=Decimal("8322.00"), vat_rate=Decimal("10"), vat=Decimal("832.20"), total_ttc=Decimal("9154.20"),
        certificate_missing=False,
    )
    base.update(changes)
    return OldQuote(**base)


def _check(quote):
    return check_old_quote(quote, TARIFFS, TRACKED)


def _codes(result):
    return [a.code for a in result.anomalies]


# ---------- Consistent quote ----------

def test_consistent_quote_has_no_anomaly():
    result = _check(_quote())

    assert result.canonical_number == "D2026-120"
    assert result.computed_total_ht == Decimal("8322.00")
    assert result.anomalies == ()


# ---------- Quote number and tracker ----------

def test_number_absent_from_the_tracker():
    result = _check(_quote(number="D98"))

    assert result.canonical_number == "D2026-098"
    assert result.anomalies[0].code == "numero_absent_du_suivi"
    assert result.anomalies[0].detail == "D2026-098 absent du suivi des devis"


def test_number_used_by_another_quote_in_the_tracker():
    result = _check(_quote(number="D2026-018", client="Mairie de Saint-Sylvain", file_name="devis_Pasquier_5"))

    assert result.anomalies[0].code == "numero_en_conflit"
    assert result.anomalies[0].detail == (
        "D2026-018 existe dans le suivi pour Mme Pasquier (10 610,00 € HT, TVA 20 %)")


def test_same_number_but_other_amount_is_a_conflict():
    result = _check(_quote(lines=(_line("1", "Fenêtre bois 2 vantaux", "780.00"),), install_amount=None,
                           install_label=None, total_ht=Decimal("780.00"), vat=Decimal("78.00"),
                           total_ttc=Decimal("858.00")))

    assert "numero_en_conflit" in _codes(result)


def test_unknown_number_format_is_not_guessed():
    result = _check(_quote(number="DV90"))

    assert result.canonical_number is None
    assert result.anomalies[0].code == "numero_format_inconnu"
    assert result.anomalies[0].detail == "numéro DV90 : format inconnu du suivi des devis"


def test_missing_number():
    result = _check(_quote(number=None))

    assert result.anomalies[0].code == "numero_illisible"


def test_file_named_after_another_client():
    result = _check(_quote(file_name="devis_Tilleuls_1"))

    assert _codes(result) == ["fichier_autre_client"]
    assert result.anomalies[0].detail == "fichier « devis_Tilleuls_1 », devis au nom de Mme Nguyen"


def test_file_name_matching_any_word_of_the_client_is_fine():
    assert _check(_quote(client="M. Le Goff", file_name="devis_le-goff_4",
                         number="D2026-120")).anomalies[0].code == "numero_en_conflit"
    # Only the conflict (other client in the tracker), not the file name.
    assert "fichier_autre_client" not in _codes(_check(_quote(client="M. Le Goff", file_name="devis_Goff_4")))


# ---------- Lines ----------

def test_unit_price_different_from_the_tariff():
    result = _check(_quote(lines=(_line("6", "Fenêtre PVC 2 vantaux", "3690.00"),), install_amount=None,
                           install_label=None, total_ht=Decimal("3690.00"), vat=Decimal("369.00"),
                           total_ttc=Decimal("4059.00")))

    assert "prix_different_du_tarif" in _codes(result)
    detail = next(a.detail for a in result.anomalies if a.code == "prix_different_du_tarif")
    assert detail == "ligne 1 Fenêtre PVC 2 vantaux : 615,00 € l'unité pour un prix de vente de 612,00 €"


def test_line_label_not_in_the_tariffs():
    result = _check(_quote(lines=(_line("1", "Fenêtre cintrée", "900.00"),), install_amount=None,
                           install_label=None, total_ht=Decimal("900.00"), vat=Decimal("90.00"),
                           total_ttc=Decimal("990.00")))

    assert "designation_hors_tarif" in _codes(result)
    assert next(a.detail for a in result.anomalies if a.code == "designation_hors_tarif") == (
        "ligne 1 : « Fenêtre cintrée » absente des tarifs")


@pytest.mark.parametrize(("line", "detail"), [
    (_line(None, "Fenêtre PVC 2 vantaux", "612.00"), "ligne 1 : quantité absente"),
    (_line("1", "Fenêtre PVC 2 vantaux", None), "ligne 1 : montant absent"),
])
def test_incomplete_line(line, detail):
    result = _check(_quote(lines=(line,), install_amount=None, install_label=None, total_ht=Decimal("612.00"),
                           vat=Decimal("61.20"), total_ttc=Decimal("673.20")))

    assert next(a.detail for a in result.anomalies if a.code == "ligne_incomplete") == detail


def test_quote_without_lines():
    result = _check(_quote(lines=(), install_amount=None, install_label=None, total_ht=Decimal("0"),
                           vat=Decimal("0"), total_ttc=Decimal("0")))

    assert "aucune_ligne" in _codes(result)


def test_install_written_without_amount():
    result = _check(_quote(number="D2026-121", install_label="Pose incluse ?", install_amount=None,
                           total_ht=Decimal("7122.00"),
                           vat=Decimal("712.20"), total_ttc=Decimal("7834.20")))

    assert _codes(result) == ["pose_non_chiffree"]
    assert result.anomalies[0].detail == "« Pose incluse ? » sans montant"
    assert result.computed_total_ht == Decimal("7122.00")


# ---------- Totals, to the cent ----------

def test_total_ht_different_from_the_sum_of_lines():
    result = _check(_quote(total_ht=Decimal("8422.00"), vat=Decimal("842.20"), total_ttc=Decimal("9264.20")))

    # The printed total also differs from the tracker (8 322 €): conflict reported too.
    assert next(a.detail for a in result.anomalies if a.code == "total_ht_incoherent") == (
        "total HT imprimé 8 422,00 €, somme des lignes 8 322,00 €")


def test_vat_amount_different_from_rate_times_total():
    result = _check(_quote(vat=Decimal("830.00"), total_ttc=Decimal("9152.00")))

    assert _codes(result) == ["tva_incoherente"]
    assert result.anomalies[0].detail == "TVA imprimée 830,00 €, 10 % de 8 322,00 € = 832,20 €"


def test_one_cent_ttc_gap_is_reported():
    # devis D2026-099: 14 865,00 + 817,58 = 15 682,58, printed 15 682,57.
    result = _check(_quote(
        lines=(_line("2", "Volet battant bois", "760.00"), _line("3", "Volet roulant électrique", "1485.00"),
               _line("6", "Fenêtre alu 1 vantail", "3240.00"), _line("4", "Porte d'entrée alu", "8600.00")),
        install_amount=Decimal("780"), total_ht=Decimal("14865.00"), vat_rate=Decimal("5.5"),
        vat=Decimal("817.58"), total_ttc=Decimal("15682.57"), certificate_missing=True, number="D2026-120",
    ))

    ttc = next(a for a in result.anomalies if a.code == "ttc_incoherent")
    assert ttc.detail == "TTC imprimé 15 682,57 €, calculé 15 682,58 €"


# ---------- VAT rules ----------

def test_reduced_vat_without_certificate():
    result = _check(_quote(vat_rate=Decimal("5.5"), vat=Decimal("457.71"), total_ttc=Decimal("8779.71"),
                           certificate_missing=True))

    assert _codes(result) == ["tva_reduite_sans_attestation"]
    assert result.anomalies[0].detail == "TVA 5,5 % alors que l'attestation de TVA réduite n'est pas fournie"


def test_certificate_missing_at_standard_rate_is_not_an_anomaly():
    result = _check(_quote(vat_rate=Decimal("20"), vat=Decimal("1664.40"), total_ttc=Decimal("9986.40"),
                           certificate_missing=True))

    assert result.anomalies == ()


def test_reduced_vat_for_a_town_hall():
    result = _check(_quote(client="Mairie de Saint-Sylvain", file_name="devis_saint-sylvain_5"))

    assert "tva_reduite_client_non_particulier" in _codes(result)
    assert next(a.detail for a in result.anomalies if a.code == "tva_reduite_client_non_particulier") == (
        "TVA 10 % pour Mairie de Saint-Sylvain : client non particulier, 20 % attendus sauf local d'habitation")


@pytest.mark.parametrize("client", ["SARL Bati Ouest", "Société Durand", "Entreprise Martin", "SAS Toit"])
def test_company_keywords_are_recognised(client):
    result = _check(_quote(client=client, file_name=f"devis_{client}"))

    assert "tva_reduite_client_non_particulier" in _codes(result)


@pytest.mark.parametrize("client", ["M. Sassier", "SCI Tilleuls"])
def test_keywords_match_whole_words_and_sci_is_not_flagged(client):
    result = _check(_quote(client=client, file_name=f"devis_{client}"))

    assert "tva_reduite_client_non_particulier" not in _codes(result)


def test_anomalies_come_in_a_fixed_order():
    result = _check(_quote(number="D98", file_name="devis_Pasquier_3", client="Mairie de Beaucouzé",
                           install_label="Pose incluse ?", install_amount=None, vat_rate=Decimal("5.5"),
                           vat=Decimal("391.71"), total_ttc=Decimal("7513.72"), certificate_missing=True,
                           total_ht=Decimal("7122.00")))

    assert _codes(result) == ["numero_absent_du_suivi", "fichier_autre_client", "pose_non_chiffree",
                              "ttc_incoherent", "tva_reduite_sans_attestation",
                              "tva_reduite_client_non_particulier"]

"""Specification of supplier invoice controls and extraction scoring (fictive invoices)."""

from datetime import date
from decimal import Decimal

from app.domain.invoices import (
    AMOUNT_TOLERANCE,
    PRICE_GAP_RATIO,
    Invoice,
    InvoiceLine,
    check_invoice,
    compare_extraction,
    normalize_ref,
)
from app.domain.quotes import Tariff


def _tariff(ref, purchase):
    return Tariff(ref=ref, designation=None, purchase_price_ht=Decimal(purchase), sale_price=None,
                  sale_price_approx=False, supplier=None, supplier_source=None, update_source=None)


TARIFFS = [_tariff("FEN-PVC-2V", "100.00"), _tariff("PF-PVC", "200.00"), _tariff("VB-BOIS", "50.00")]


def _line(ref, quantity, price, designation="Article"):
    return InvoiceLine(ref=ref, designation=designation,
                       quantity=None if quantity is None else Decimal(quantity),
                       unit_price_ht=None if price is None else Decimal(price))


def _invoice(lines, total_ht="", vat="", ttc="", vat_rate="20", notes=(), number="FA1",
             day=date(2026, 9, 1), supplier="KPRO"):
    # By default the totals are the exact ones of the lines.
    computed = sum((l.quantity * l.unit_price_ht).quantize(Decimal("0.01")) for l in lines
                   if l.quantity is not None and l.unit_price_ht is not None)
    total = Decimal(total_ht) if total_ht else computed
    tax = Decimal(vat) if vat else (total * Decimal(vat_rate) / 100).quantize(Decimal("0.01"))
    return Invoice(supplier=supplier, number=number, date=day, lines=tuple(lines), total_ht=total,
                   vat_rate=Decimal(vat_rate), vat=tax, total_ttc=Decimal(ttc) if ttc else total + tax,
                   notes=tuple(notes))


def _codes(check):
    return [anomaly.code for anomaly in check.anomalies]


def test_constants():
    assert AMOUNT_TOLERANCE == Decimal("0.01")
    assert PRICE_GAP_RATIO == Decimal("0.05")


# ---------- References ----------

def test_normalize_ref_ignores_case_spaces_and_separators():
    for raw in ("FEN PVC 2V", "fenpvc2v", "FEN-PVC-2V", "FEN_PVC.2V", " Fen-Pvc 2v "):
        assert normalize_ref(raw) == "FENPVC2V"
    assert normalize_ref("") == ""


# ---------- Coherent invoice ----------

def test_coherent_invoice_has_no_anomaly_and_line_totals_are_computed():
    invoice = _invoice([_line("FEN PVC 2V", "3", "102.50"), _line("PFPVC", "2", "199.99")])

    check = check_invoice(invoice, TARIFFS)

    assert _codes(check) == []
    assert check.computed_total_ht == Decimal("707.48")
    assert [(l.position, l.tariff_ref, l.line_total, l.tariff_price, l.gap_pct) for l in check.lines] == [
        (1, "FEN-PVC-2V", Decimal("307.50"), Decimal("100.00"), Decimal("2.5")),
        (2, "PF-PVC", Decimal("399.98"), Decimal("200.00"), Decimal("0.0")),
    ]


# ---------- Totals ----------

def test_total_ht_different_from_the_sum_of_lines():
    check = check_invoice(_invoice([_line("FEN-PVC-2V", "2", "100")], total_ht="210.00"), TARIFFS)

    assert _codes(check) == ["total_ht_incoherent"]
    assert "200" in check.anomalies[0].detail and "210" in check.anomalies[0].detail


def test_one_cent_rounding_gap_is_tolerated():
    check = check_invoice(_invoice([_line("FEN-PVC-2V", "2", "100")], total_ht="200.01"), TARIFFS)

    assert "total_ht_incoherent" not in _codes(check)


def test_vat_and_ttc_are_checked_against_the_printed_total():
    lines = [_line("FEN-PVC-2V", "1", "100")]

    assert _codes(check_invoice(_invoice(lines, vat="25.00", ttc="125.00"), TARIFFS)) == ["tva_incoherente"]
    assert _codes(check_invoice(_invoice(lines, ttc="130.00"), TARIFFS)) == ["ttc_incoherent"]


def test_missing_fields_are_reported_and_their_checks_skipped():
    invoice = Invoice(supplier=None, number=None, date=None, lines=(_line("FEN-PVC-2V", "1", "100"),),
                      total_ht=None, vat_rate=None, vat=None, total_ttc=None, notes=())

    check = check_invoice(invoice, TARIFFS)

    assert _codes(check) == ["champ_absent"] * 7
    assert [a.detail for a in check.anomalies] == [
        "fournisseur", "numéro", "date", "total HT", "taux de TVA", "TVA", "total TTC"]


def test_invoice_without_lines():
    check = check_invoice(_invoice([], total_ht="0.00"), TARIFFS)

    assert _codes(check) == ["aucune_ligne"]


def test_incomplete_line_is_reported_and_the_total_is_not_checked():
    invoice = _invoice([_line("FEN-PVC-2V", None, "100"), _line("PF-PVC", "1", "200")], total_ht="400.00")

    check = check_invoice(invoice, TARIFFS)

    assert _codes(check) == ["ligne_incomplete"]
    assert check.anomalies[0].detail == "ligne 1 : quantité absente"
    assert check.computed_total_ht is None
    assert check.lines[0].line_total is None


# ---------- Tariffs ----------

def test_unknown_reference_and_price_above_tariff():
    invoice = _invoice([
        _line("FEN-PVC-2V", "1", "105.00"),   # +5.0 %: not "more than 5 %"
        _line("VBBOIS", "1", "53.10"),        # +6.2 %
        _line("PORTE-XYZ", "1", "80.00"),     # not in the tariffs
    ])

    check = check_invoice(invoice, TARIFFS)

    assert _codes(check) == ["prix_au_dessus_tarif", "reference_inconnue"]
    assert check.anomalies[0].detail == "ligne 2 VBBOIS : 53,10 € HT pour un tarif de 50,00 € (+6,2 %)"
    assert check.anomalies[1].detail == "ligne 3 : PORTE-XYZ"
    assert [(l.tariff_ref, l.gap_pct) for l in check.lines] == [
        ("FEN-PVC-2V", Decimal("5.0")), ("VB-BOIS", Decimal("6.2")), (None, None)]


def test_price_below_tariff_is_not_an_anomaly():
    check = check_invoice(_invoice([_line("PF-PVC", "1", "150.00")]), TARIFFS)

    assert _codes(check) == []
    assert check.lines[0].gap_pct == Decimal("-25.0")


def test_tariff_without_purchase_price_gives_no_gap():
    tariffs = [Tariff(ref="PF-PVC", designation=None, purchase_price_ht=None, sale_price=None,
                      sale_price_approx=False, supplier=None, supplier_source=None, update_source=None)]

    check = check_invoice(_invoice([_line("PF-PVC", "1", "150.00")]), tariffs)

    assert (check.lines[0].tariff_ref, check.lines[0].gap_pct) == ("PF-PVC", None)
    assert _codes(check) == []


# ---------- Handwritten notes ----------

def test_notes_about_credit_note_and_payment():
    lines = [_line("PF-PVC", "1", "200")]

    assert _codes(check_invoice(_invoice(lines, notes=["voir avoir"]), TARIFFS)) == ["mention_avoir"]
    assert _codes(check_invoice(_invoice(lines, notes=["PAYÉ"]), TARIFFS)) == ["mention_paiement"]


def test_payment_dated_before_the_invoice_is_inconsistent():
    lines = [_line("PF-PVC", "1", "200")]

    check = check_invoice(_invoice(lines, notes=["payé chq 12/03"], day=date(2026, 9, 1)), TARIFFS)

    assert _codes(check) == ["mention_paiement", "date_paiement_incoherente"]
    assert check.anomalies[1].detail == "paiement noté le 12/03/2026, facture du 01/09/2026"


def test_payment_dated_after_the_invoice_is_fine():
    lines = [_line("PF-PVC", "1", "200")]

    check = check_invoice(_invoice(lines, notes=["payé chq 12/10"], day=date(2026, 9, 1)), TARIFFS)

    assert _codes(check) == ["mention_paiement"]


# ---------- Extraction scoring ----------

TRUTH = _invoice([_line("FEN PVC 2V", "6", "379.79"), _line("PF PVC", "4", "598.80")],
                 notes=["PAYÉ"], number="F-9694", day=date(2026, 3, 17), supplier="MENUIZ'OUEST")


def _found(**changes):
    values = {"supplier": TRUTH.supplier, "number": TRUTH.number, "date": TRUTH.date, "lines": TRUTH.lines,
              "total_ht": TRUTH.total_ht, "vat_rate": TRUTH.vat_rate, "vat": TRUTH.vat,
              "total_ttc": TRUTH.total_ttc, "notes": TRUTH.notes}
    values.update(changes)
    return Invoice(**values)


def test_perfect_extraction_scores_every_field():
    scores = compare_extraction(_found(supplier="Menuiz'Ouest", lines=(
        _line("FENPVC2V", "6", "379.79"), _line("PF-PVC", "4", "598.8"))), TRUTH)

    assert [s.field for s in scores] == [
        "fournisseur", "numéro", "date", "total HT", "TVA", "total TTC", "mentions",
        "ligne 1 référence", "ligne 1 quantité", "ligne 1 prix unitaire",
        "ligne 2 référence", "ligne 2 quantité", "ligne 2 prix unitaire",
    ]
    assert all(s.ok for s in scores)


def test_wrong_or_missing_values_are_counted_as_errors():
    found = _found(number="F-9649", notes=(), lines=(_line("FEN PVC 2V", None, "379.79"),))

    scores = {s.field: s.ok for s in compare_extraction(found, TRUTH)}

    assert scores["numéro"] is False
    assert scores["mentions"] is False
    assert scores["ligne 1 quantité"] is False
    assert scores["ligne 1 référence"] is True
    assert scores["ligne 2 référence"] is False
    assert scores["ligne 2 prix unitaire"] is False
    # fournisseur, date, total HT, TVA, total TTC, ligne 1 référence, ligne 1 prix unitaire
    assert sum(scores.values()) == 7


def test_an_invented_note_is_an_error():
    scores = {s.field: s.ok for s in compare_extraction(_found(notes=("PAYÉ", "voir avoir")), TRUTH)}

    assert scores["mentions"] is False

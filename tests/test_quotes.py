"""Specification of the quote-tracking cleaning rules (values taken from Bruno's real file)."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from app.domain.quotes import (
    QUOTE_YEAR,
    canonical_quote_number,
    clean_quotes,
    normalize_client,
    parse_quote_date,
    parse_reminders,
    parse_status,
    parse_vat_label,
    split_items,
    tariff_from_row,
)

NNBSP = " "


# ---------- Quote number ----------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("D2026-001", "D2026-001"),
        ("D2", "D2026-002"),
        ("2026/7", "D2026-007"),
        ("D26", "D2026-026"),
        (" d2026-010 ", "D2026-010"),
        ("2026/93", "D2026-093"),
    ],
)
def test_canonical_quote_number_accepts_the_four_formats(raw, expected):
    assert canonical_quote_number(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "X12", "D2026-", "2025/7", "D2025-003", "D0", 12])
def test_canonical_quote_number_rejects_unreadable_or_other_year(raw):
    with pytest.raises(ValueError):
        canonical_quote_number(raw)


def test_quote_year_is_2026():
    assert QUOTE_YEAR == 2026


# ---------- Date ----------


@pytest.mark.parametrize(
    ("raw", "expected", "year_missing"),
    [
        (datetime(2026, 11, 28, 0, 0), date(2026, 11, 28), False),
        ("17/02/2026", date(2026, 2, 17), False),
        ("17-10-26", date(2026, 10, 17), False),
        ("11/10", date(2026, 10, 11), True),
        ("15/07", date(2026, 7, 15), True),
    ],
)
def test_parse_quote_date_reads_day_first_and_completes_year(raw, expected, year_missing):
    assert parse_quote_date(raw) == (expected, year_missing)


@pytest.mark.parametrize("raw", [None, "", "  "])
def test_parse_quote_date_empty_is_none(raw):
    assert parse_quote_date(raw) == (None, False)


@pytest.mark.parametrize("raw", ["31/02", "13/13/2026", "hier", "2026-10-11T00:00", "1/2/3/4"])
def test_parse_quote_date_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_quote_date(raw)


# ---------- VAT label ----------


@pytest.mark.parametrize(
    ("raw", "rate", "rge"),
    [
        ("5,5 RGE", Decimal("5.5"), True),
        ("5.5%", Decimal("5.5"), False),
        ("5,5", Decimal("5.5"), False),
        ("10%", Decimal("10"), False),
        ("10", Decimal("10"), False),
        ("20", Decimal("20"), False),
        (20, Decimal("20"), False),
    ],
)
def test_parse_vat_label(raw, rate, rge):
    label = parse_vat_label(raw)

    assert label.rate == rate
    assert label.rge_mentioned is rge


@pytest.mark.parametrize("raw", ["?", None, "", "  "])
def test_parse_vat_label_unknown_rate_is_none(raw):
    assert parse_vat_label(raw).rate is None


@pytest.mark.parametrize("raw", ["7", "abc", "5,5 TTC"])
def test_parse_vat_label_rejects_unexpected_values(raw):
    with pytest.raises(ValueError):
        parse_vat_label(raw)


# ---------- Status and reminders ----------


@pytest.mark.parametrize(
    ("raw", "status", "interpreted"),
    [
        ("signé", "signe", False),
        ("SIGNE", "signe", False),
        ("ok", "signe", True),
        ("envoyé", "envoye", False),
        ("relancé 2x", "relance", False),
        ("en attente", "en_attente", False),
        ("à refaire", "a_refaire", False),
        ("perdu", "perdu", False),
    ],
)
def test_parse_status(raw, status, interpreted):
    assert parse_status(raw) == (status, interpreted)


@pytest.mark.parametrize("raw", [None, "", "  "])
def test_parse_status_empty_is_none(raw):
    assert parse_status(raw) == (None, False)


def test_parse_status_rejects_unknown_value():
    with pytest.raises(ValueError):
        parse_status("bof")


@pytest.mark.parametrize(
    ("cell", "status_text", "expected"),
    [
        (None, None, 0),
        ("x", None, 1),
        ("oui", "envoyé", 1),
        ("2", None, 2),
        (2, None, 2),
        (None, "relancé 2x", 2),
        ("x", "relancé 2x", 2),
    ],
)
def test_parse_reminders(cell, status_text, expected):
    assert parse_reminders(cell, status_text) == expected


@pytest.mark.parametrize("cell", ["beaucoup", "-1", "2.5"])
def test_parse_reminders_rejects_invalid(cell):
    with pytest.raises(ValueError):
        parse_reminders(cell, None)


# ---------- Client ----------


@pytest.mark.parametrize(
    ("raw", "name", "key", "kind"),
    [
        ("Mme Pasquier", "Mme Pasquier", "mme pasquier", "particulier"),
        ("MME PASQUIER", "Mme Pasquier", "mme pasquier", "particulier"),
        ("M. DROUET", "M. Drouet", "m drouet", "particulier"),
        ("MME BERTRAND-LEMOINE", "Mme Bertrand-Lemoine", "mme bertrand lemoine", "particulier"),
        ("M. et Mme Gaudin", "M. et Mme Gaudin", "m et mme gaudin", "particulier"),
        ("Copro. Résidence du Lac", "Copro. Résidence du Lac", "copro residence du lac", "copropriete"),
        ("SCI Les Tilleuls", "SCI Les Tilleuls", "sci les tilleuls", "sci"),
        ("Mairie de Saint-Sylvain", "Mairie de Saint-Sylvain", "mairie de saint sylvain", "collectivite"),
        ("  Mme   Nguyen ", "Mme Nguyen", "mme nguyen", "particulier"),
    ],
)
def test_normalize_client(raw, name, key, kind):
    client = normalize_client(raw)

    assert (client.name, client.key, client.kind) == (name, key, kind)


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_normalize_client_rejects_empty(raw):
    with pytest.raises(ValueError):
        normalize_client(raw)


# ---------- Items ----------


def test_split_items():
    assert split_items("Porte d'entrée alu, Fenêtre alu 1 vantail,  Volet battant bois ,") == [
        "Porte d'entrée alu",
        "Fenêtre alu 1 vantail",
        "Volet battant bois",
    ]


@pytest.mark.parametrize("raw", [None, "", " , "])
def test_split_items_empty(raw):
    assert split_items(raw) == []


# ---------- Personal tariffs ----------


@pytest.mark.parametrize(
    ("row", "sale_price", "approx", "supplier"),
    [
        ({"réf": "FEN-PVC-2V", "désignation": "Fenêtre PVC 2 vantaux", "prix achat HT": 379.44,
          "prix vente": 612, "fournisseur": "FenêtrAlu", "MAJ": "?"}, Decimal("612"), False, "FenêtrAlu"),
        ({"réf": "BAIE-ALU-240", "désignation": "Baie coulissante alu 240", "prix achat HT": 1475.6,
          "prix vente": "2380€", "fournisseur": "kpro", "MAJ": "mars"}, Decimal("2380"), False, "KPRO"),
        ({"réf": "PE-ALU", "désignation": "Porte d'entrée alu", "prix achat HT": 1333,
          "prix vente": "~2150", "fournisseur": "kpro", "MAJ": "?"}, Decimal("2150"), True, "KPRO"),
        ({"réf": "FEN-BOIS-2V", "désignation": "Fenêtre bois 2 vantaux", "prix achat HT": 483.6,
          "prix vente": "780€", "fournisseur": "Kpro (nouveau tarif?)", "MAJ": "01/2026"}, Decimal("780"), False, "KPRO"),
        ({"réf": "PF-PVC", "désignation": "Porte-fenêtre PVC", "prix achat HT": 551.8,
          "prix vente": "890€", "fournisseur": "Menuiz'Ouest", "MAJ": "mars"}, Decimal("890"), False, "Menuiz'Ouest"),
    ],
)
def test_tariff_from_row(row, sale_price, approx, supplier):
    tariff = tariff_from_row(row)

    assert tariff.ref == row["réf"]
    assert tariff.sale_price == sale_price
    assert tariff.sale_price_approx is approx
    assert tariff.supplier == supplier
    assert tariff.supplier_source == row["fournisseur"]
    assert tariff.purchase_price_ht == Decimal(str(row["prix achat HT"]))


def test_tariff_from_row_rejects_missing_ref():
    with pytest.raises(ValueError):
        tariff_from_row({"réf": None, "désignation": "x", "prix achat HT": 1, "prix vente": 2, "fournisseur": "kpro"})


# ---------- Whole sheet ----------

TARIFF_REFS = {
    "Fenêtre PVC 2 vantaux": "FEN-PVC-2V",
    "Porte d'entrée alu": "PE-ALU",
    "Baie coulissante alu 240": "BAIE-ALU-240",
    "Volet battant bois": "VB-BOIS",
    "Fenêtre bois 2 vantaux": "FEN-BOIS-2V",
}


def _row(excel_row, number, **values):
    base = {
        "N°": number,
        "date": "17/02/2026",
        "client": "M. Hamon",
        "ville": "Angers",
        "objet": "Fenêtre PVC 2 vantaux",
        "montant": 612,
        "TVA?": "5,5",
        "statut": "envoyé",
        "relance": None,
        "remarque": None,
    }
    base.update(values)
    return {"ligne_excel": excel_row, **base}


def test_clean_quotes_builds_a_clean_quote_with_sources_and_lines():
    rows = [
        _row(5, "D2026-003", date="10/11", client="MME PASQUIER", objet="Porte d'entrée alu, Volet battant bois",
             montant=f"8{NNBSP}330€", **{"TVA?": "5,5 RGE"}, statut="ok", relance="2")
    ]

    result = clean_quotes(rows, TARIFF_REFS)

    quote = result.quotes[0]
    assert quote.number == "D2026-003"
    assert quote.number_source == "D2026-003"
    assert quote.quote_date == date(2026, 11, 10)
    assert quote.date_source == "10/11"
    assert quote.client.name == "Mme Pasquier"
    assert quote.amount_ht == Decimal("8330")
    assert quote.amount_source == f"8{NNBSP}330€"
    assert quote.vat_rate == Decimal("5.5")
    assert quote.rge_mentioned is True
    assert quote.status == "signe"
    assert quote.status_source == "ok"
    assert quote.reminders == 2
    assert quote.excel_row == 5
    assert [(line.position, line.designation, line.tariff_ref) for line in quote.lines] == [
        (1, "Porte d'entrée alu", "PE-ALU"),
        (2, "Volet battant bois", "VB-BOIS"),
    ]
    assert set(quote.anomalies) == {"date_sans_annee", "statut_interprete"}


def test_clean_quotes_flags_missing_and_unknown_values():
    rows = [_row(7, "D9", date=None, montant=None, **{"TVA?": "?"}, statut=None, objet="Escalier chêne")]

    quote = clean_quotes(rows, TARIFF_REFS).quotes[0]

    assert set(quote.anomalies) == {"date_absente", "montant_absent", "tva_inconnue", "statut_absent", "article_inconnu"}
    assert quote.lines[0].tariff_ref is None


def test_clean_quotes_drops_only_identical_rows_marked_doublon():
    original = _row(29, "D26", relance="x", remarque="attente aides MaPrimeRénov")
    marked = _row(30, "D26", relance=None, remarque="DOUBLON")

    result = clean_quotes([original, marked], TARIFF_REFS)

    assert [q.excel_row for q in result.quotes] == [29]
    assert [(d.excel_row, d.number) for d in result.dropped] == [(30, "D2026-026")]
    assert result.dropped[0].reason == "doublon marqué, identique à la ligne 29"


def test_clean_quotes_keeps_a_doublon_mark_without_identical_row():
    rows = [_row(10, "D2026-040", remarque="DOUBLON")]

    result = clean_quotes(rows, TARIFF_REFS)

    assert result.dropped == ()
    assert "doublon_suspect" in result.quotes[0].anomalies


def test_clean_quotes_flags_suspected_duplicates():
    rows = [
        _row(37, "D33", client="Mme Chauvin", ville="Trélazé", montant="14050",
             objet="Baie coulissante alu 240, Porte d'entrée alu", remarque="doublon ?"),
        _row(81, "D73", client="Mme Chauvin", ville="Angers", montant=14050,
             objet="Baie coulissante alu 240, Porte d'entrée alu"),
        _row(90, "D2026-082", remarque="doublon ?"),
        _row(91, "D2026-083", client="M. Le Goff", montant=999),
    ]

    quotes = {q.number: q for q in clean_quotes(rows, TARIFF_REFS).quotes}

    assert "doublon_suspect" in quotes["D2026-033"].anomalies
    assert "doublon_suspect" in quotes["D2026-073"].anomalies
    assert "doublon_suspect" in quotes["D2026-082"].anomalies
    assert "doublon_suspect" not in quotes["D2026-083"].anomalies


def test_clean_quotes_rejects_unreadable_rows_without_stopping():
    rows = [_row(3, "D2026-001"), _row(4, "XYZ"), _row(5, "D2026-002", date="31/02")]

    result = clean_quotes(rows, TARIFF_REFS)

    assert [q.number for q in result.quotes] == ["D2026-001"]
    assert [(r.excel_row, r.number_source) for r in result.rejected] == [(4, "XYZ"), (5, "D2026-002")]
    assert all(r.reason for r in result.rejected)
    assert result.rows_read == 3


def test_clean_quotes_rejects_a_reused_number_that_is_not_a_duplicate():
    rows = [_row(3, "D2026-001", montant=100), _row(4, "D1", montant=200)]

    result = clean_quotes(rows, TARIFF_REFS)

    assert [q.excel_row for q in result.quotes] == [3]
    assert [r.excel_row for r in result.rejected] == [4]


def test_clean_quotes_empty_sheet():
    result = clean_quotes([], TARIFF_REFS)

    assert (result.quotes, result.dropped, result.rejected, result.rows_read) == ((), (), (), 0)

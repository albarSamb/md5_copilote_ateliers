"""Old PDF quote reading (step 10): text parsing and file checks. No real PDF from the pack."""

from decimal import Decimal

import pytest

from app.domain.old_quotes import OldQuoteLine
from app.ingest import old_quotes as ingest
from app.ingest.old_quotes import OldQuoteReadError, parse_old_quote_text, pdf_text

TEXT = """ATELIERS MICHEL
(entreprise fictive) Angers
DEVIS n° DV31
Client : M. Exemple
Avrillé
1 x Porte d'entrée alu 2 150.00 €
4 x Baie coulissante alu 240 9 520.00 €
3 x Volet roulant électrique 1 485.00 €
Pose incluse ? -
Total HT 13155.00
TVA 10% 1315.50
TTC 14470.50
Attestation TVA réduite : NON FOURNIE
DONNÉES FICTIVES · exercice pédagogique MD5"""


def test_parse_reads_header_lines_totals_and_certificate():
    quote = parse_old_quote_text(TEXT, "devis_Exemple_1")

    assert (quote.file_name, quote.number, quote.client, quote.city) == (
        "devis_Exemple_1", "DV31", "M. Exemple", "Avrillé")
    assert quote.lines[0] == OldQuoteLine(Decimal("1"), "Porte d'entrée alu", Decimal("2150.00"))
    assert (quote.install_label, quote.install_amount) == ("Pose incluse ?", None)
    assert (quote.total_ht, quote.vat_rate, quote.vat, quote.total_ttc) == (
        Decimal("13155.00"), Decimal("10"), Decimal("1315.50"), Decimal("14470.50"))
    assert quote.certificate_missing is True


def test_number_at_the_end_of_a_label_stays_in_the_label():
    # Regression: "Baie coulissante alu 240 9 520.00 €" was read as label "Baie coulissante alu", 2 409 520 €.
    quote = parse_old_quote_text(TEXT, "devis_Exemple_1")

    assert quote.lines[1] == OldQuoteLine(Decimal("4"), "Baie coulissante alu 240", Decimal("9520.00"))


def test_install_with_an_amount():
    quote = parse_old_quote_text("Pose et dépose 780 €\nTotal HT 780.00", "f")

    assert (quote.install_label, quote.install_amount) == ("Pose et dépose", Decimal("780"))


def test_no_certificate_mention():
    assert parse_old_quote_text("DEVIS n° D98\nTVA 5.5% 425.70", "f").certificate_missing is False


def test_empty_text_gives_an_empty_quote():
    quote = parse_old_quote_text("", "f")

    assert (quote.number, quote.client, quote.lines, quote.total_ht) == (None, None, (), None)


def test_pdf_text_refuses_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        pdf_text(tmp_path / "absent.pdf")


def test_pdf_text_refuses_other_formats(tmp_path):
    path = tmp_path / "devis.docx"
    path.write_bytes(b"x")

    with pytest.raises(OldQuoteReadError, match="Format"):
        pdf_text(path)


def test_pdf_text_refuses_too_big_files(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "MAX_PDF_BYTES", 3)
    path = tmp_path / "devis.pdf"
    path.write_bytes(b"%PDF-1.4")

    with pytest.raises(OldQuoteReadError, match="trop gros"):
        pdf_text(path)


def test_pdf_text_refuses_broken_pdf(tmp_path):
    path = tmp_path / "devis.pdf"
    path.write_bytes(b"not a pdf at all")

    with pytest.raises(OldQuoteReadError, match="illisible"):
        pdf_text(path)

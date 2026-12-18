"""Invoice readers (step 9): image checks, VLM answer parsing, OCR box layout, JSON round trip. No network."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.invoices import Invoice, InvoiceLine
from app.ingest import invoices as ingest
from app.ingest.invoices import (
    Box,
    InvoiceReadError,
    image_bytes,
    invoice_from_dict,
    invoice_id,
    invoice_to_dict,
    parse_amount,
    parse_day,
    parse_ocr_boxes,
    parse_vlm_answer,
    read_with_ocr,
    read_with_vlm,
)
from app.llm.client import LLMReply

VLM_JSON = """{"fournisseur": "KPRO Menuiseries", "numero": "FA0001", "date": "27/01/2026",
"lignes": [{"reference": "VB-BOIS", "designation": "Volet battant bois", "quantite": 2,
            "prix_unitaire_ht": "53,10"}],
"total_ht": 106.2, "taux_tva": 20, "tva": "21,24", "total_ttc": "127,44", "mentions": ["  voir avoir ", ""]}"""


class FakeLLM:
    def __init__(self, content):
        self.content = content
        self.messages = None

    def chat(self, messages, tools):
        self.messages = messages
        return LLMReply(content=self.content, tool_calls=(), tokens=0)


# ---------- Values ----------

@pytest.mark.parametrize(("value", "expected"), [
    ("1 548,72 €", Decimal("1548.72")), ("312.76", Decimal("312.76")), (6, Decimal("6")),
    (106.2, Decimal("106.2")), ("", None), (None, None), ("abc", None), (True, None),
])
def test_parse_amount(value, expected):
    assert parse_amount(value) == expected


@pytest.mark.parametrize(("value", "expected"), [
    ("Date : 27/01/2026", date(2026, 1, 27)), ("2026-09-01", date(2026, 9, 1)),
    ("31/02/2026", None), ("", None), (None, None),
])
def test_parse_day(value, expected):
    assert parse_day(value) == expected


def test_invoice_id_is_the_final_number_of_the_file_name():
    assert invoice_id(Path("scan_Num├®risation_20260392.jpg")) == "20260392"
    assert invoice_id(Path("facture.png")) == "facture"


def test_invoice_dict_round_trip_keeps_every_value():
    invoice = parse_vlm_answer(VLM_JSON)

    assert invoice_from_dict(invoice_to_dict(invoice)) == invoice


def test_invoice_from_empty_dict_gives_an_empty_invoice():
    assert invoice_from_dict({}) == Invoice(None, None, None, (), None, None, None, None, ())


# ---------- Image checks ----------

def test_image_bytes_reads_a_supported_image(tmp_path):
    path = tmp_path / "scan.JPG"
    path.write_bytes(b"jpeg")

    assert image_bytes(path) == b"jpeg"


def test_image_bytes_refuses_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        image_bytes(tmp_path / "absent.jpg")


def test_image_bytes_refuses_other_formats(tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(b"%PDF")

    with pytest.raises(InvoiceReadError, match="Format"):
        image_bytes(path)


def test_image_bytes_refuses_too_big_images(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "MAX_IMAGE_BYTES", 3)
    path = tmp_path / "scan.png"
    path.write_bytes(b"1234")

    with pytest.raises(InvoiceReadError, match="trop grosse"):
        image_bytes(path)


# ---------- Vision model ----------

def test_parse_vlm_answer_converts_values():
    invoice = parse_vlm_answer(f"```json\n{VLM_JSON}\n```")

    assert invoice == Invoice(
        supplier="KPRO Menuiseries", number="FA0001", date=date(2026, 1, 27),
        lines=(InvoiceLine("VB-BOIS", "Volet battant bois", Decimal("2"), Decimal("53.10")),),
        total_ht=Decimal("106.2"), vat_rate=Decimal("20"), vat=Decimal("21.24"), total_ttc=Decimal("127.44"),
        notes=("voir avoir",),
    )


def test_parse_vlm_answer_accepts_missing_fields():
    invoice = parse_vlm_answer('{"numero": 4288}')

    assert invoice.number == "4288"
    assert invoice.lines == ()
    assert invoice.total_ht is None


@pytest.mark.parametrize("content", [None, "", "Je ne peux pas lire cette image.", "{pas du json}",
                                     '{"lignes": "aucune"}'])
def test_parse_vlm_answer_refuses_unusable_answers(content):
    with pytest.raises(InvoiceReadError):
        parse_vlm_answer(content)


def test_read_with_vlm_sends_the_image_as_data_url(tmp_path):
    path = tmp_path / "scan.png"
    path.write_bytes(b"png")
    llm = FakeLLM(VLM_JSON)

    invoice = read_with_vlm(path, llm)

    assert invoice.number == "FA0001"
    parts = llm.messages[0]["content"]
    assert parts[1]["image_url"]["url"] == "data:image/png;base64,cG5n"


# ---------- Classic OCR ----------

def _scan_boxes():
    """Fictive invoice laid out like the scans: header left, table, totals right, handwritten note left."""
    return [
        Box(40, 30, 50, "KPRO Menuiseries"),
        Box(600, 30, 50, "Facture n° FA0001"),
        Box(600, 60, 80, "Date : 27/01/2026"),
        Box(40, 200, 220, "Réf."), Box(200, 202, 222, "Désignation"), Box(520, 204, 224, "Qté"),
        Box(620, 206, 226, "PU HT"),
        Box(40, 240, 260, "VB-BOIS"), Box(200, 242, 262, "Volet battant bois"), Box(620, 244, 264, "53,10"),
        Box(40, 280, 300, "PF-PVC"), Box(200, 282, 302, "Porte-fenêtre PVC"), Box(620, 284, 304, "587,50"),
        Box(600, 400, 420, "Total HT : 693,70"),
        Box(600, 430, 450, "TVA 20% : 138,74"),
        Box(600, 460, 480, "Total TTC : 832,44"),
        Box(60, 470, 500, "voir avoir"),
        Box(40, 900, 920, "Facture fictive - exercice pédagogique"),
    ]


def test_parse_ocr_boxes_rebuilds_the_invoice():
    invoice = parse_ocr_boxes(_scan_boxes())

    assert invoice.supplier == "KPRO Menuiseries"
    assert invoice.number == "FA0001"
    assert invoice.date == date(2026, 1, 27)
    # No quantity box: the quantity stays unknown, as on the real scans.
    assert invoice.lines == (
        InvoiceLine("VB-BOIS", "Volet battant bois", None, Decimal("53.10")),
        InvoiceLine("PF-PVC", "Porte-fenêtre PVC", None, Decimal("587.50")),
    )
    assert (invoice.total_ht, invoice.vat_rate, invoice.vat, invoice.total_ttc) == (
        Decimal("693.70"), Decimal("20"), Decimal("138.74"), Decimal("832.44"))
    assert invoice.notes == ("voir avoir",)


def test_parse_ocr_boxes_ignores_amounts_without_cents():
    boxes = [b for b in _scan_boxes() if not b.text.startswith("TVA")] + [Box(600, 430, 450, "TVA 20% : 196364")]

    assert parse_ocr_boxes(boxes).vat is None


def test_parse_ocr_boxes_without_boxes_gives_an_empty_invoice():
    assert parse_ocr_boxes([]) == Invoice(None, None, None, (), None, None, None, None, ())


def test_read_with_ocr_converts_engine_boxes(tmp_path):
    path = tmp_path / "scan.jpg"
    path.write_bytes(b"jpg")

    def engine(content):
        assert content == b"jpg"
        return [([[40, 30], [300, 30], [300, 50], [40, 50]], "KPRO Menuiseries", 0.99)], None

    assert read_with_ocr(path, engine).supplier == "KPRO Menuiseries"

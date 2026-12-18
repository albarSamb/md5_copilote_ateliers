"""Read scanned supplier invoices (step 9) with a vision model (VLM) or classic OCR.

Both readers return an ``Invoice``: values are copied as printed, never computed. Controls are done by
``app.domain.invoices.check_invoice``. Run locally by scripts (data stays out of the deployed app).
"""

import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.domain.invoices import Invoice, InvoiceLine
from app.llm.client import LLMClient

MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_SUFFIXES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}

VLM_PROMPT = """Lis cette facture fournisseur scannée et recopie ses valeurs telles qu'elles sont imprimées.
Ne calcule rien. Mets null pour une valeur absente ou illisible.
Réponds uniquement avec un objet JSON :
{"fournisseur": str, "numero": str, "date": "JJ/MM/AAAA",
 "lignes": [{"reference": str, "designation": str, "quantite": nombre, "prix_unitaire_ht": nombre}],
 "total_ht": nombre, "taux_tva": nombre, "tva": nombre, "total_ttc": nombre,
 "mentions": [str]}
"mentions" contient les annotations manuscrites ou tamponnées hors du tableau (ex. « voir avoir », « PAYÉ »),
recopiées exactement ; [] s'il n'y en a pas. N'y mets ni l'adresse, ni le client, ni le pied de page."""


class InvoiceReadError(ValueError):
    """The image could not be read or the reader returned an unusable result."""


def image_bytes(path: Path) -> bytes:
    """Validated image content (existence, type, size)."""
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        raise InvoiceReadError(f"Format d'image non pris en charge : {path.suffix}")
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise InvoiceReadError(f"Image trop grosse (> {MAX_IMAGE_BYTES} octets) : {path.name}")
    return path.read_bytes()


# ---------- Values ----------

_AMOUNT = re.compile(r"\d[\d\s ]*(?:[.,]\d{1,2})?")
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def parse_amount(value: object) -> Decimal | None:
    """ "1 548,72", "312.76", 1548.72 -> Decimal; anything else -> None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    match = _AMOUNT.search(str(value))
    if not match:
        return None
    try:
        return Decimal(re.sub(r"[\s ]", "", match.group()).replace(",", "."))
    except InvalidOperation:
        return None


def parse_day(value: object) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    match = _DATE.search(text)
    try:
        if match:
            return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        return date.fromisoformat(text)
    except ValueError:
        return None


def _text(value: object) -> str | None:
    return None if value is None or not str(value).strip() else str(value).strip()


def invoice_id(path: Path) -> str:
    """Stable id of a scan: the final number of its file name (the names carry broken accents)."""
    match = re.search(r"(\d+)$", path.stem)
    return match.group(1) if match else path.stem


def invoice_to_dict(invoice: Invoice) -> dict:
    def amount(value: Decimal | None) -> str | None:
        return None if value is None else f"{value:f}"

    return {
        "supplier": invoice.supplier, "number": invoice.number,
        "date": invoice.date.isoformat() if invoice.date else None,
        "lines": [{"ref": line.ref, "designation": line.designation, "quantity": amount(line.quantity),
                   "unit_price_ht": amount(line.unit_price_ht)} for line in invoice.lines],
        "total_ht": amount(invoice.total_ht), "vat_rate": amount(invoice.vat_rate), "vat": amount(invoice.vat),
        "total_ttc": amount(invoice.total_ttc), "notes": list(invoice.notes),
    }


def invoice_from_dict(data: dict) -> Invoice:
    return Invoice(
        supplier=_text(data.get("supplier")), number=_text(data.get("number")), date=parse_day(data.get("date")),
        lines=tuple(InvoiceLine(ref=str(line.get("ref") or ""), designation=_text(line.get("designation")),
                                quantity=parse_amount(line.get("quantity")),
                                unit_price_ht=parse_amount(line.get("unit_price_ht")))
                    for line in data.get("lines") or []),
        total_ht=parse_amount(data.get("total_ht")), vat_rate=parse_amount(data.get("vat_rate")),
        vat=parse_amount(data.get("vat")), total_ttc=parse_amount(data.get("total_ttc")),
        notes=tuple(str(note) for note in data.get("notes") or []),
    )


# ---------- Vision model ----------

class _LineOut(BaseModel):
    reference: str | None = None
    designation: str | None = None
    quantite: float | int | str | None = None
    prix_unitaire_ht: float | int | str | None = None


class _InvoiceOut(BaseModel):
    fournisseur: str | None = None
    numero: str | int | None = None
    date: str | None = None
    lignes: list[_LineOut] = []
    total_ht: float | int | str | None = None
    taux_tva: float | int | str | None = None
    tva: float | int | str | None = None
    total_ttc: float | int | str | None = None
    mentions: list[str] | None = []


def parse_vlm_answer(content: str | None) -> Invoice:
    """Validate the model's JSON answer (fenced or not) and convert it into an Invoice."""
    text = (content or "").strip()
    fenced = re.search(r"\{.*\}", text, re.DOTALL)
    if not fenced:
        raise InvoiceReadError("Réponse du modèle sans objet JSON")
    try:
        data = _InvoiceOut.model_validate(json.loads(fenced.group()))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise InvoiceReadError(f"Réponse du modèle invalide : {exc}") from exc
    return Invoice(
        supplier=_text(data.fournisseur),
        number=_text(data.numero),
        date=parse_day(data.date),
        lines=tuple(
            InvoiceLine(ref=_text(line.reference) or "", designation=_text(line.designation),
                        quantity=parse_amount(line.quantite), unit_price_ht=parse_amount(line.prix_unitaire_ht))
            for line in data.lignes
        ),
        total_ht=parse_amount(data.total_ht),
        vat_rate=parse_amount(data.taux_tva),
        vat=parse_amount(data.tva),
        total_ttc=parse_amount(data.total_ttc),
        notes=tuple(note.strip() for note in data.mentions or [] if note and note.strip()),
    )


def read_with_vlm(path: Path, llm: LLMClient) -> Invoice:
    content = image_bytes(path)
    mime = IMAGE_SUFFIXES[path.suffix.lower()]
    url = f"data:{mime};base64,{base64.b64encode(content).decode()}"
    reply = llm.chat([{"role": "user", "content": [
        {"type": "text", "text": VLM_PROMPT},
        {"type": "image_url", "image_url": {"url": url}},
    ]}], [])
    return parse_vlm_answer(reply.content)


# ---------- Classic OCR ----------

@dataclass(frozen=True)
class Box:
    x: float
    top: float
    bottom: float
    text: str

    @property
    def flat(self) -> str:
        # Headers may be read with or without accents ("Réf." / "Ref."): compare without them.
        plain = unicodedata.normalize("NFKD", self.text)
        return re.sub(r"\s+", "", "".join(c for c in plain if not unicodedata.combining(c))).lower()


_COLUMNS = (("ref", "ref"), ("designation", "designation"), ("qte", "qte"), ("puht", "price"))
_COLUMN_TOLERANCE = 20
_NOTES_MAX_X = 400


def _find(boxes: list[Box], *needles: str) -> Box | None:
    return next((box for box in boxes if any(needle in box.flat for needle in needles)), None)


def parse_ocr_boxes(boxes: list[Box]) -> Invoice:
    """Rebuild an invoice from OCR text boxes, using their position on the page."""
    if not boxes:
        return Invoice(None, None, None, (), None, None, None, None, ())
    footer = _find(boxes, "fictive")
    header_boxes = sorted((b for b in boxes if b.x < _NOTES_MAX_X), key=lambda b: b.top)
    supplier = header_boxes[0].text.strip() if header_boxes else None

    number_box = _find(boxes, "facture")
    number = None
    if number_box:
        match = re.search(r"facture\s*n\s*[°º]?\s*:?\s*(\S+)", re.sub(r"\s+", "", number_box.text), re.IGNORECASE)
        number = match.group(1) if match else None
    date_box = _find(boxes, "date")
    invoice_date = parse_day(date_box.text) if date_box else None

    total_box = _find(boxes, "totalht")
    vat_box = next((b for b in boxes if b.flat.startswith("tva")), None)
    ttc_box = _find(boxes, "ttc")
    vat_rate = None
    if vat_box:
        rate = re.match(r"tva(\d+(?:[.,]\d+)?)%", vat_box.flat)
        vat_rate = Decimal(rate.group(1).replace(",", ".")) if rate else None

    def amount_after_colon(box: Box | None) -> Decimal | None:
        if box is None:
            return None
        tail = box.text.split(":", 1)[-1]
        return parse_amount(tail) if re.search(r"\d[.,]\d{2}\b", tail) else None

    # Table: between the column headers and the totals; columns found from their header boxes.
    columns = {}
    for needle, name in _COLUMNS:
        header = next((b for b in boxes if b.flat.rstrip(".").startswith(needle)), None)
        if header is not None:
            columns[name] = header
    lines: list[InvoiceLine] = []
    if "ref" in columns:
        # The scan is tilted: the first row of the left column can be above the right headers' bottom.
        table_top = min(header.bottom for header in columns.values()) - 5
        table_bottom = total_box.top if total_box else (footer.top if footer else float("inf"))
        starts = sorted(((header.x, name) for name, header in columns.items()), reverse=True)
        cells: dict[str, list[Box]] = {name: [] for name in columns}
        for box in boxes:
            if not (table_top < box.top < table_bottom) or box in columns.values():
                continue
            name = next((n for x, n in starts if box.x + _COLUMN_TOLERANCE >= x), None)
            if name:
                cells[name].append(box)
        for name in cells:
            cells[name].sort(key=lambda b: b.top)
        refs = cells["ref"]

        def cell(name: str, index: int, ref: Box) -> Box | None:
            column = cells.get(name, [])
            if len(column) == len(refs):
                return column[index]  # the scan is tilted: same rank is more reliable than same height
            near = [b for b in column if abs((b.top + b.bottom) / 2 - (ref.top + ref.bottom) / 2) < 15]
            return near[0] if near else None

        for index, ref in enumerate(refs):
            designation, quantity, price = (cell(n, index, ref) for n in ("designation", "qte", "price"))
            lines.append(InvoiceLine(
                ref=ref.text.strip(),
                designation=designation.text.strip() if designation else None,
                quantity=parse_amount(quantity.text) if quantity else None,
                unit_price_ht=parse_amount(price.text) if price else None,
            ))

    notes_top = total_box.top - 10 if total_box else float("inf")
    notes = tuple(
        box.text.strip() for box in sorted(boxes, key=lambda b: b.top)
        if box.x < _NOTES_MAX_X and box.top >= notes_top and box is not footer
    )
    return Invoice(
        supplier=supplier, number=number, date=invoice_date, lines=tuple(lines),
        total_ht=amount_after_colon(total_box), vat_rate=vat_rate, vat=amount_after_colon(vat_box),
        total_ttc=amount_after_colon(ttc_box), notes=notes,
    )


def read_with_ocr(path: Path, engine=None) -> Invoice:
    """OCR with rapidocr (development dependency, imported only when used)."""
    content = image_bytes(path)
    if engine is None:
        from rapidocr_onnxruntime import RapidOCR

        engine = RapidOCR()
    result, _ = engine(content)
    boxes = [Box(x=float(box[0][0]), top=float(box[0][1]), bottom=float(box[2][1]), text=str(text))
             for box, text, _score in result or []]
    return parse_ocr_boxes(boxes)

"""Supplier invoices (step 9): controls computed by code, and scoring of an extraction against ground truth.

Rules: docs/etapes/09-factures-scannees.md.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.domain.quotes import Tariff

AMOUNT_TOLERANCE = Decimal("0.01")
PRICE_GAP_RATIO = Decimal("0.05")
CENT = Decimal("0.01")
PERCENT_PRECISION = Decimal("0.1")
PRICE_ABOVE_TARIFF = "prix_au_dessus_tarif"

_REF_SEPARATORS = re.compile(r"[\s\-_.]+")
_NOTE_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})\b")


@dataclass(frozen=True)
class InvoiceLine:
    ref: str
    designation: str | None
    quantity: Decimal | None
    unit_price_ht: Decimal | None


@dataclass(frozen=True)
class Invoice:
    supplier: str | None
    number: str | None
    date: date | None
    lines: tuple[InvoiceLine, ...]
    total_ht: Decimal | None
    vat_rate: Decimal | None
    vat: Decimal | None
    total_ttc: Decimal | None
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class LineCheck:
    position: int
    ref: str
    tariff_ref: str | None
    line_total: Decimal | None
    tariff_price: Decimal | None
    gap_pct: Decimal | None


@dataclass(frozen=True)
class InvoiceAnomaly:
    code: str
    detail: str


@dataclass(frozen=True)
class InvoiceCheck:
    lines: tuple[LineCheck, ...]
    computed_total_ht: Decimal | None
    anomalies: tuple[InvoiceAnomaly, ...]


@dataclass(frozen=True)
class ReadInvoice:
    """One scan as read by one reader, with its checks: what gets stored."""

    file_id: str
    reader: str
    invoice: Invoice
    check: InvoiceCheck


@dataclass(frozen=True)
class FieldScore:
    field: str
    expected: object
    found: object
    ok: bool


def normalize_ref(ref: str) -> str:
    """Upper case without spaces, hyphens, underscores or dots: "FEN PVC 2V" -> "FENPVC2V"."""
    return _REF_SEPARATORS.sub("", ref or "").upper()


def _plain(text: str | None) -> str:
    """Lower case, no accents, letters and digits only (supplier names, notes)."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in decomposed.lower() if char.isalnum())


def _euros(value: Decimal) -> str:
    return f"{value.quantize(CENT):f}".replace(".", ",") + " €"


def _percent(value: Decimal) -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{value:f}".replace(".", ",") + " %"


def _line_checks(lines, tariffs) -> tuple[list[LineCheck], list[InvoiceAnomaly]]:
    by_ref = {normalize_ref(tariff.ref): tariff for tariff in tariffs}
    checks, anomalies = [], []
    for position, line in enumerate(lines, start=1):
        missing = [label for label, value in (("quantité absente", line.quantity), ("prix absent", line.unit_price_ht))
                   if value is None]
        if missing:
            detail = missing[0] if len(missing) == 1 else "quantité et prix absents"
            anomalies.append(InvoiceAnomaly("ligne_incomplete", f"ligne {position} : {detail}"))
        line_total = None if missing else (line.quantity * line.unit_price_ht).quantize(CENT, rounding=ROUND_HALF_UP)

        tariff = by_ref.get(normalize_ref(line.ref))
        if tariff is None:
            anomalies.append(InvoiceAnomaly("reference_inconnue", f"ligne {position} : {line.ref}"))
            checks.append(LineCheck(position, line.ref, None, line_total, None, None))
            continue
        price = tariff.purchase_price_ht
        gap = None
        if price and line.unit_price_ht is not None:
            gap = ((line.unit_price_ht - price) / price * 100).quantize(PERCENT_PRECISION, rounding=ROUND_HALF_UP)
            if line.unit_price_ht > price * (1 + PRICE_GAP_RATIO):
                anomalies.append(InvoiceAnomaly(
                    PRICE_ABOVE_TARIFF,
                    f"ligne {position} {line.ref} : {_euros(line.unit_price_ht)} HT pour un tarif de "
                    f"{_euros(price)} ({_percent(gap)})"))
        checks.append(LineCheck(position, line.ref, tariff.ref, line_total, price, gap))
    return checks, anomalies


def _note_anomalies(notes, invoice_date: date | None) -> list[InvoiceAnomaly]:
    anomalies = []
    for note in notes:
        plain = _plain(note)
        if "avoir" in plain:
            anomalies.append(InvoiceAnomaly("mention_avoir", note))
        if "paye" in plain:
            anomalies.append(InvoiceAnomaly("mention_paiement", note))
            match = _NOTE_DATE.search(note)
            if match and invoice_date is not None:
                try:
                    paid = date(invoice_date.year, int(match.group(2)), int(match.group(1)))
                except ValueError:
                    continue
                if paid < invoice_date:
                    anomalies.append(InvoiceAnomaly(
                        "date_paiement_incoherente",
                        f"paiement noté le {paid:%d/%m/%Y}, facture du {invoice_date:%d/%m/%Y}"))
    return anomalies


def check_invoice(invoice: Invoice, tariffs: list[Tariff]) -> InvoiceCheck:
    """Controls of one invoice; the order of anomalies is fixed (fields, lines, totals, notes)."""
    anomalies = [
        InvoiceAnomaly("champ_absent", label)
        for label, value in (("fournisseur", invoice.supplier), ("numéro", invoice.number), ("date", invoice.date),
                             ("total HT", invoice.total_ht), ("taux de TVA", invoice.vat_rate),
                             ("TVA", invoice.vat), ("total TTC", invoice.total_ttc))
        if value is None or (isinstance(value, str) and not value.strip())
    ]
    if not invoice.lines:
        anomalies.append(InvoiceAnomaly("aucune_ligne", "aucune ligne lue"))

    checks, line_anomalies = _line_checks(invoice.lines, tariffs)
    anomalies.extend(line_anomalies)

    totals = [check.line_total for check in checks]
    computed = sum(totals, Decimal("0")) if invoice.lines and None not in totals else None
    if computed is not None and invoice.total_ht is not None and abs(computed - invoice.total_ht) > AMOUNT_TOLERANCE:
        anomalies.append(InvoiceAnomaly(
            "total_ht_incoherent",
            f"somme des lignes {_euros(computed)}, total HT imprimé {_euros(invoice.total_ht)}"))
    if invoice.total_ht is not None and invoice.vat_rate is not None and invoice.vat is not None:
        expected_vat = (invoice.total_ht * invoice.vat_rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        if abs(expected_vat - invoice.vat) > AMOUNT_TOLERANCE:
            anomalies.append(InvoiceAnomaly(
                "tva_incoherente", f"TVA attendue {_euros(expected_vat)}, imprimée {_euros(invoice.vat)}"))
    if invoice.total_ht is not None and invoice.vat is not None and invoice.total_ttc is not None:
        expected_ttc = invoice.total_ht + invoice.vat
        if abs(expected_ttc - invoice.total_ttc) > AMOUNT_TOLERANCE:
            anomalies.append(InvoiceAnomaly(
                "ttc_incoherent", f"TTC attendu {_euros(expected_ttc)}, imprimé {_euros(invoice.total_ttc)}"))

    anomalies.extend(_note_anomalies(invoice.notes, invoice.date))
    return InvoiceCheck(tuple(checks), computed, tuple(anomalies))


def _same_amount(a: Decimal | None, b: Decimal | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= AMOUNT_TOLERANCE / 2


def compare_extraction(found: Invoice, truth: Invoice) -> list[FieldScore]:
    """One score per field of the ground truth; a missing line or value is an error."""
    scores = [
        FieldScore("fournisseur", truth.supplier, found.supplier,
                   bool(_plain(truth.supplier)) and _plain(truth.supplier) == _plain(found.supplier)),
        FieldScore("numéro", truth.number, found.number,
                   (truth.number or "").strip() == (found.number or "").strip() and bool(truth.number)),
        FieldScore("date", truth.date, found.date, truth.date is not None and truth.date == found.date),
        FieldScore("total HT", truth.total_ht, found.total_ht, _same_amount(truth.total_ht, found.total_ht)),
        FieldScore("TVA", truth.vat, found.vat, _same_amount(truth.vat, found.vat)),
        FieldScore("total TTC", truth.total_ttc, found.total_ttc, _same_amount(truth.total_ttc, found.total_ttc)),
        FieldScore("mentions", truth.notes, found.notes,
                   sorted(_plain(n) for n in truth.notes) == sorted(_plain(n) for n in found.notes)),
    ]
    for position, expected in enumerate(truth.lines, start=1):
        line = found.lines[position - 1] if position <= len(found.lines) else None
        scores += [
            FieldScore(f"ligne {position} référence", expected.ref, line and line.ref,
                       line is not None and normalize_ref(line.ref) == normalize_ref(expected.ref)),
            FieldScore(f"ligne {position} quantité", expected.quantity, line and line.quantity,
                       line is not None and line.quantity is not None and line.quantity == expected.quantity),
            FieldScore(f"ligne {position} prix unitaire", expected.unit_price_ht, line and line.unit_price_ht,
                       line is not None and _same_amount(line.unit_price_ht, expected.unit_price_ht)),
        ]
    return scores

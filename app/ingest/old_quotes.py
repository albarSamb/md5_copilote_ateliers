"""Read the old PDF quotes (step 10): text extraction with pypdf (development dependency, local scripts only),
then a line-by-line parse. Checks are in app/domain/old_quotes.py.
"""

import re
from decimal import Decimal
from pathlib import Path

from app.domain.old_quotes import OldQuote, OldQuoteLine
from app.ingest.invoices import parse_amount

MAX_PDF_BYTES = 2 * 1024 * 1024

_NUMBER = re.compile(r"DEVIS\s+n\S*\s*(\S+)", re.IGNORECASE)
_CLIENT = re.compile(r"^Client\s*:\s*(.+)$", re.IGNORECASE)
# Amount: plain digits or thousands groups ("9 520.00"), so a number ending a label stays in the label.
_AMOUNT = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?"
_LINE = re.compile(rf"^(\d+(?:[.,]\d+)?)\s*x\s+(.+?)\s+({_AMOUNT})\s*€$", re.IGNORECASE)
_INSTALL = re.compile(rf"^(Pose.*?)\s+(-|{_AMOUNT}\s*€?)$", re.IGNORECASE)
_TOTAL_HT = re.compile(r"^Total\s+HT\s+(.+)$", re.IGNORECASE)
_VAT = re.compile(r"^TVA\s+(\d+(?:[.,]\d+)?)\s*%\s+(.+)$", re.IGNORECASE)
_TTC = re.compile(r"^TTC\s+(.+)$", re.IGNORECASE)


class OldQuoteReadError(ValueError):
    """The PDF could not be read."""


def pdf_text(path: Path) -> str:
    """Text of the first page; the file is checked first (existence, type, size)."""
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".pdf":
        raise OldQuoteReadError(f"Format non pris en charge : {path.suffix}")
    if path.stat().st_size > MAX_PDF_BYTES:
        raise OldQuoteReadError(f"PDF trop gros (> {MAX_PDF_BYTES} octets) : {path.name}")
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except PdfReadError as exc:
        raise OldQuoteReadError(f"PDF illisible : {path.name}") from exc


def parse_old_quote_text(text: str, file_name: str) -> OldQuote:
    rows = [row.strip() for row in text.splitlines() if row.strip()]
    number = client = city = install_label = None
    install_amount = total_ht = vat_rate = vat = total_ttc = None
    lines: list[OldQuoteLine] = []
    for index, row in enumerate(rows):
        if match := _NUMBER.search(row):
            number = match.group(1)
        elif match := _CLIENT.match(row):
            client = match.group(1).strip()
            following = rows[index + 1] if index + 1 < len(rows) else ""
            if following and not _LINE.match(following):
                city = following
        elif match := _LINE.match(row):
            lines.append(OldQuoteLine(quantity=Decimal(match.group(1).replace(",", ".")),
                                      label=match.group(2).strip(), amount_ht=parse_amount(match.group(3))))
        elif match := _INSTALL.match(row):
            install_label = match.group(1).strip()
            install_amount = None if match.group(2) == "-" else parse_amount(match.group(2))
        elif match := _TOTAL_HT.match(row):
            total_ht = parse_amount(match.group(1))
        elif match := _VAT.match(row):
            vat_rate = Decimal(match.group(1).replace(",", "."))
            vat = parse_amount(match.group(2))
        elif match := _TTC.match(row):
            total_ttc = parse_amount(match.group(1))
    lowered = text.lower()
    return OldQuote(
        file_name=file_name, number=number, client=client, city=city, lines=tuple(lines),
        install_label=install_label, install_amount=install_amount, total_ht=total_ht, vat_rate=vat_rate, vat=vat,
        total_ttc=total_ttc, certificate_missing="attestation" in lowered and "non fournie" in lowered,
    )


def read_old_quote(path: Path) -> OldQuote:
    return parse_old_quote_text(pdf_text(path), path.stem)

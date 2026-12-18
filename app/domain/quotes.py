"""Cleaning rules for Bruno's quote-tracking sheet. Pure functions: no file, no database.

Assumptions (documented with their evidence in docs/etapes/04-nettoyage-devis.md):
dates without a year are in 2026 and read day first; amounts are excluding VAT (HT).
"""

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from app.domain.parsing import parse_amount, parse_number
from app.domain.text import normalize

QUOTE_YEAR = 2026
ALLOWED_VAT_RATES = {Decimal("5.5"), Decimal("10"), Decimal("20")}

_NUMBER = re.compile(r"^(?:D(?:(?P<dyear>\d{4})-)?|(?P<syear>\d{4})/)(?P<seq>\d+)$", re.IGNORECASE)
_DATE = re.compile(r"^(?P<day>\d{1,2})[/-](?P<month>\d{1,2})(?:[/-](?P<year>\d{2}|\d{4}))?$")
_REMINDERS_IN_STATUS = re.compile(r"relance\w*\s*(\d+)\s*x")

_STATUSES = {
    "signe": ("signe", False),
    "ok": ("signe", True),
    "envoye": ("envoye", False),
    "en attente": ("en_attente", False),
    "a refaire": ("a_refaire", False),
    "perdu": ("perdu", False),
}
_TITLES = {"mme": "Mme", "m.": "M.", "m": "M.", "mlle": "Mlle", "et": "et"}
_CLIENT_KINDS = (("copro", "copropriete"), ("sci ", "sci"), ("mairie", "collectivite"))
_SUPPLIERS = {"fenetralu": "FenêtrAlu", "kpro": "KPRO", "menuiz": "Menuiz'Ouest"}

DUPLICATE_MARK = "doublon"


# ---------- Value parsers ----------


def canonical_quote_number(raw: object) -> str:
    """D2026-001, D2, 2026/7 and D26 all become D2026-NNN."""
    if not isinstance(raw, str):
        raise ValueError(f"Numéro de devis illisible : {raw!r}")
    match = _NUMBER.match(raw.strip())
    if not match:
        raise ValueError(f"Numéro de devis illisible : {raw!r}")
    year = match["dyear"] or match["syear"]
    if year is not None and int(year) != QUOTE_YEAR:
        raise ValueError(f"Numéro d'une autre année que {QUOTE_YEAR} : {raw!r}")
    sequence = int(match["seq"])
    if sequence < 1:
        raise ValueError(f"Numéro de devis invalide : {raw!r}")
    return f"D{QUOTE_YEAR}-{sequence:03d}"


def parse_quote_date(raw: object) -> tuple[date | None, bool]:
    """Return (date, year_was_missing). Day first; missing year -> QUOTE_YEAR."""
    if isinstance(raw, datetime):
        return raw.date(), False
    if isinstance(raw, date):
        return raw, False
    text = "" if raw is None else str(raw).strip()
    if not text:
        return None, False
    match = _DATE.match(text)
    if not match:
        raise ValueError(f"Date illisible : {raw!r}")
    year_text = match["year"]
    if year_text is None:
        year, missing = QUOTE_YEAR, True
    else:
        year, missing = int(year_text) + (2000 if len(year_text) == 2 else 0), False
    try:
        return date(year, int(match["month"]), int(match["day"])), missing
    except ValueError as exc:
        raise ValueError(f"Date impossible : {raw!r}") from exc


@dataclass(frozen=True)
class VatLabel:
    rate: Decimal | None
    rge_mentioned: bool


def parse_vat_label(raw: object) -> VatLabel:
    if raw is None or (isinstance(raw, str) and raw.strip() in {"", "?"}):
        return VatLabel(rate=None, rge_mentioned=False)
    if isinstance(raw, (int, float, Decimal)) and not isinstance(raw, bool):
        rate, rge = parse_number(raw), False
    else:
        text = str(raw).upper()
        rge = "RGE" in text
        rate = parse_number(text.replace("RGE", "").replace("%", ""))
    if rate not in ALLOWED_VAT_RATES:
        raise ValueError(f"Taux de TVA inattendu : {raw!r}")
    return VatLabel(rate=rate, rge_mentioned=rge)


def parse_status(raw: object) -> tuple[str | None, bool]:
    """Return (status, interpreted). 'ok' counts as signed but is flagged as interpreted."""
    key = normalize(None if raw is None else str(raw))
    if not key:
        return None, False
    if key.startswith("relance"):
        return "relance", False
    if key not in _STATUSES:
        raise ValueError(f"Statut inconnu : {raw!r}")
    return _STATUSES[key]


def parse_reminders(cell: object, status_text: object) -> int:
    count = 0
    if isinstance(cell, int) and not isinstance(cell, bool):
        if cell < 0:
            raise ValueError(f"Nombre de relances invalide : {cell!r}")
        count = cell
    elif cell is not None and str(cell).strip():
        text = str(cell).strip().lower()
        if text in {"x", "oui"}:
            count = 1
        elif text.isdigit():
            count = int(text)
        else:
            raise ValueError(f"Relances illisibles : {cell!r}")
    status_key = normalize(None if status_text is None else str(status_text))
    match = _REMINDERS_IN_STATUS.search(status_key.replace(" ", "")) or _REMINDERS_IN_STATUS.search(status_key)
    if match:
        count = max(count, int(match.group(1)))
    elif status_key.startswith("relance"):
        count = max(count, 1)
    return count


@dataclass(frozen=True)
class Client:
    name: str
    key: str
    kind: str


def _recase(word: str) -> str:
    lower = word.lower()
    if lower in _TITLES:
        return _TITLES[lower]
    return "-".join(part.capitalize() for part in lower.split("-"))


def normalize_client(raw: object) -> Client:
    text = " ".join(str(raw).split()) if raw is not None else ""
    if not text:
        raise ValueError("Client absent")
    # Only names typed in capitals are re-cased: "Résidence du Lac" must keep its "du".
    name = " ".join(_recase(word) for word in text.split()) if text == text.upper() else text
    key = normalize(name)
    kind = next((kind for prefix, kind in _CLIENT_KINDS if key.startswith(prefix)), "particulier")
    return Client(name=name, key=key, kind=kind)


def split_items(raw: object) -> list[str]:
    if raw is None:
        return []
    return [part.strip() for part in str(raw).split(",") if part.strip()]


# ---------- Personal tariffs ----------


@dataclass(frozen=True)
class Tariff:
    ref: str
    designation: str | None
    purchase_price_ht: Decimal | None
    sale_price: Decimal | None
    sale_price_approx: bool
    supplier: str | None
    supplier_source: str | None
    update_source: str | None


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def tariff_from_row(row: Mapping[str, object]) -> Tariff:
    ref = _text(row.get("réf"))
    if ref is None:
        raise ValueError("Référence de tarif absente")
    sale_raw = row.get("prix vente")
    approx = isinstance(sale_raw, str) and sale_raw.strip().startswith("~")
    if approx:
        sale_raw = sale_raw.strip().lstrip("~")
    supplier_source = _text(row.get("fournisseur"))
    first_word = normalize(supplier_source).split(" ")[0] if supplier_source else ""
    return Tariff(
        ref=ref,
        designation=_text(row.get("désignation")),
        purchase_price_ht=parse_amount(row.get("prix achat HT")),
        sale_price=parse_amount(sale_raw),
        sale_price_approx=approx,
        supplier=_SUPPLIERS.get(first_word, supplier_source),
        supplier_source=supplier_source,
        update_source=_text(row.get("MAJ")),
    )


# ---------- Whole sheet ----------


@dataclass(frozen=True)
class QuoteLine:
    position: int
    designation: str
    tariff_ref: str | None


@dataclass(frozen=True)
class Quote:
    number: str
    number_source: str
    quote_date: date | None
    date_source: str | None
    client: Client
    city: str | None
    amount_ht: Decimal | None
    amount_source: str | None
    vat_rate: Decimal | None
    vat_source: str | None
    rge_mentioned: bool
    status: str | None
    status_source: str | None
    reminders: int
    remark: str | None
    excel_row: int
    lines: tuple[QuoteLine, ...]
    anomalies: tuple[str, ...]


@dataclass(frozen=True)
class DroppedRow:
    excel_row: int
    number: str
    reason: str


@dataclass(frozen=True)
class RejectedRow:
    excel_row: int
    number_source: str
    reason: str


@dataclass(frozen=True)
class CleaningResult:
    quotes: tuple[Quote, ...]
    dropped: tuple[DroppedRow, ...]
    rejected: tuple[RejectedRow, ...]
    rows_read: int


def _source(value: object) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    return _text(value)


def _quote_from_row(row: Mapping[str, object], tariff_index: Mapping[str, str]) -> Quote:
    anomalies: list[str] = []
    number = canonical_quote_number(row.get("N°"))
    quote_date, year_missing = parse_quote_date(row.get("date"))
    if quote_date is None:
        anomalies.append("date_absente")
    elif year_missing:
        anomalies.append("date_sans_annee")
    amount = parse_amount(row.get("montant"))
    if amount is None:
        anomalies.append("montant_absent")
    vat = parse_vat_label(row.get("TVA?"))
    if vat.rate is None:
        anomalies.append("tva_inconnue")
    status, interpreted = parse_status(row.get("statut"))
    if status is None:
        anomalies.append("statut_absent")
    elif interpreted:
        anomalies.append("statut_interprete")
    lines = tuple(
        QuoteLine(position, designation, tariff_index.get(normalize(designation)))
        for position, designation in enumerate(split_items(row.get("objet")), start=1)
    )
    if any(line.tariff_ref is None for line in lines):
        anomalies.append("article_inconnu")
    remark = _text(row.get("remarque"))
    if remark and DUPLICATE_MARK in normalize(remark):
        anomalies.append("doublon_suspect")
    return Quote(
        number=number,
        number_source=str(row.get("N°")).strip(),
        quote_date=quote_date,
        date_source=_source(row.get("date")),
        client=normalize_client(row.get("client")),
        city=_text(row.get("ville")),
        amount_ht=amount,
        amount_source=_source(row.get("montant")),
        vat_rate=vat.rate,
        vat_source=_source(row.get("TVA?")),
        rge_mentioned=vat.rge_mentioned,
        status=status,
        status_source=_source(row.get("statut")),
        reminders=parse_reminders(row.get("relance"), row.get("statut")),
        remark=remark,
        excel_row=int(row["ligne_excel"]),
        lines=lines,
        anomalies=tuple(anomalies),
    )


def _content(quote: Quote) -> tuple:
    """What must match for a row marked DOUBLON to be an exact copy (reminders and remark may differ)."""
    return (
        quote.quote_date,
        quote.client.key,
        quote.city,
        quote.amount_ht,
        quote.vat_rate,
        quote.rge_mentioned,
        quote.status,
        tuple(line.designation for line in quote.lines),
    )


def _is_duplicate_mark(remark: str | None) -> bool:
    return remark is not None and normalize(remark) == DUPLICATE_MARK


def _with_anomaly(quote: Quote, code: str) -> Quote:
    if code in quote.anomalies:
        return quote
    return replace(quote, anomalies=(*quote.anomalies, code))


def clean_quotes(rows: Sequence[Mapping[str, object]], tariff_refs: Mapping[str, str]) -> CleaningResult:
    tariff_index = {normalize(designation): ref for designation, ref in tariff_refs.items()}
    kept: dict[str, Quote] = {}
    dropped: list[DroppedRow] = []
    rejected: list[RejectedRow] = []

    for row in rows:
        excel_row = int(row["ligne_excel"])
        try:
            quote = _quote_from_row(row, tariff_index)
        except ValueError as exc:
            rejected.append(RejectedRow(excel_row, _text(row.get("N°")) or "", str(exc)))
            continue
        previous = kept.get(quote.number)
        if previous is None:
            kept[quote.number] = quote
        elif _is_duplicate_mark(quote.remark) and _content(quote) == _content(previous):
            dropped.append(
                DroppedRow(excel_row, quote.number, f"doublon marqué, identique à la ligne {previous.excel_row}")
            )
        else:
            rejected.append(
                RejectedRow(excel_row, quote.number_source,
                            f"numéro {quote.number} déjà utilisé ligne {previous.excel_row}")
            )

    # Near duplicates: same client, same amount, same items under another number.
    groups: dict[tuple, list[str]] = defaultdict(list)
    for number, quote in kept.items():
        if quote.amount_ht is not None:
            items = tuple(sorted(normalize(line.designation) for line in quote.lines))
            groups[(quote.client.key, quote.amount_ht, items)].append(number)
    for numbers in groups.values():
        if len(numbers) > 1:
            for number in numbers:
                kept[number] = _with_anomaly(kept[number], "doublon_suspect")

    return CleaningResult(
        quotes=tuple(kept.values()),
        dropped=tuple(dropped),
        rejected=tuple(rejected),
        rows_read=len(rows),
    )

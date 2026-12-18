"""Reading rules for the accountant's export. Pure functions: no file, no database.

Rules and anomaly codes: docs/etapes/06-compta-planning.md. Inconsistent entries are kept and flagged,
never fixed by guessing.
"""

import csv
import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.domain.parsing import parse_number
from app.domain.quotes import Client, normalize_client
from app.domain.text import normalize

ENCODING = "latin-1"
DELIMITER = ";"
BANNER_PREFIX = "#"
LINE_KEY = "ligne"
COLUMNS = ("JournalCode", "EcritureDate", "CompteNum", "CompteLib", "PieceRef", "EcritureLib", "Debit", "Credit")

SALES, PURCHASES, BANK = "VE", "AC", "BQ"
JOURNALS = (SALES, PURCHASES, BANK)
SALE_PREFIX = "fact "
CLIENT_TRANSFER = "vir client"
# Bank account 512: a debit is money coming in. These labels are payments going out.
BANK_OUTFLOWS = ("urssaf", "loyer", "carburant", "frais bancaires")

_DATE = re.compile(r"^\d{8}$")


def rows_from_export(data: bytes) -> list[dict[str, object]]:
    """Decode the export; each row carries its line number in the file."""
    lines = data.decode(ENCODING).splitlines()
    numbered = [(number, line) for number, line in enumerate(lines, start=1)
                if line.strip() and not line.startswith(BANNER_PREFIX)]
    if not numbered:
        return []
    header = next(csv.reader([numbered[0][1]], delimiter=DELIMITER))
    missing = [column for column in COLUMNS if column not in header]
    if missing:
        raise ValueError(f"Colonnes absentes de l'export : {', '.join(missing)}")
    rows = []
    for number, line in numbered[1:]:
        values = next(csv.reader(io.StringIO(line), delimiter=DELIMITER))
        rows.append({LINE_KEY: number, **dict(zip(header, values))})
    return rows


def parse_entry_date(raw: object) -> date:
    if not isinstance(raw, str) or not _DATE.match(raw.strip()):
        raise ValueError(f"Date d'écriture illisible : {raw!r}")
    try:
        return datetime.strptime(raw.strip(), "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError(f"Date d'écriture impossible : {raw!r}") from exc


@dataclass(frozen=True)
class Entry:
    line: int
    journal: str
    entry_date: date
    account: str
    account_label: str | None
    piece_ref: str | None
    label: str
    debit: Decimal | None
    credit: Decimal | None
    client: Client | None
    anomalies: tuple[str, ...]


@dataclass(frozen=True)
class RejectedEntry:
    line: int
    reason: str


@dataclass(frozen=True)
class AccountingResult:
    entries: tuple[Entry, ...]
    rejected: tuple[RejectedEntry, ...]
    rows_read: int


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _sale_client(label: str) -> Client | None:
    if not normalize(label).startswith(SALE_PREFIX):
        return None
    try:
        return normalize_client(label.strip()[len(SALE_PREFIX):])
    except ValueError:
        return None


def _anomalies(journal: str, label: str, debit: Decimal | None, credit: Decimal | None,
               client: Client | None) -> tuple[str, ...]:
    key = normalize(label)
    found = []
    if debit is not None and credit is not None:
        found.append("debit_et_credit")
    elif debit is None and credit is None:
        found.append("montant_absent")
    only_debit = debit is not None and credit is None
    only_credit = credit is not None and debit is None
    if journal == PURCHASES and "avoir" in key and only_debit:
        found.append("avoir_au_debit")
    if journal == SALES and only_debit:
        found.append("sens_douteux")
    if journal == BANK:
        outflow = any(word in key for word in BANK_OUTFLOWS)
        if (outflow and only_debit) or (key.startswith(CLIENT_TRANSFER) and only_credit):
            found.append("sens_douteux")
    if "?" in label:
        found.append("libelle_incertain")
    if journal == SALES and client is None:
        found.append("client_inconnu")
    return tuple(found)


def _entry_from_row(row: Mapping[str, object]) -> Entry:
    journal = (_text(row.get("JournalCode")) or "").upper()
    if journal not in JOURNALS:
        raise ValueError(f"Journal inconnu : {row.get('JournalCode')!r}")
    label = _text(row.get("EcritureLib")) or ""
    debit = parse_number(row.get("Debit"))
    credit = parse_number(row.get("Credit"))
    client = _sale_client(label) if journal == SALES else None
    return Entry(
        line=int(row[LINE_KEY]),
        journal=journal,
        entry_date=parse_entry_date(row.get("EcritureDate")),
        account=_text(row.get("CompteNum")) or "",
        account_label=_text(row.get("CompteLib")),
        piece_ref=_text(row.get("PieceRef")),
        label=label,
        debit=debit,
        credit=credit,
        client=client,
        anomalies=_anomalies(journal, label, debit, credit, client),
    )


def clean_entries(rows: Sequence[Mapping[str, object]]) -> AccountingResult:
    entries: list[Entry] = []
    rejected: list[RejectedEntry] = []
    for row in rows:
        try:
            entries.append(_entry_from_row(row))
        except ValueError as exc:
            rejected.append(RejectedEntry(int(row[LINE_KEY]), str(exc)))
    return AccountingResult(entries=tuple(entries), rejected=tuple(rejected), rows_read=len(rows))

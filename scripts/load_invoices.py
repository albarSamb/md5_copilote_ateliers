"""Check the read supplier invoices against Bruno's tariffs and load them (run locally, never by the deployed app).

The scans are read beforehand by `python -m eval.compare_invoices`, which saves both readers' output:
this script makes no model call.

Usage:
    python -m scripts.load_invoices --dry-run     # check and print the report only
    python -m scripts.load_invoices               # write into the database (DATABASE_URL from .env)
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from app.db import get_engine
from app.db_load import load_invoices
from app.domain.invoices import ReadInvoice, check_invoice
from app.ingest.invoices import invoice_from_dict
from app.ingest.quotes import read_quote_workbook
from scripts.load_quotes import DEFAULT_WORKBOOK

DEFAULT_EXTRACTED = Path("eval/factures_extraites.json")
DEFAULT_COMPARISON = Path("eval/factures_comparaison.json")
READERS = ("vlm", "ocr")


def read_invoices(extracted: dict, reader: str, tariffs) -> list[ReadInvoice]:
    result = []
    for item in extracted["invoices"]:
        if reader not in item:
            continue
        invoice = invoice_from_dict(item[reader])
        result.append(ReadInvoice(item["file_id"], reader, invoice, check_invoice(invoice, tariffs)))
    return result


def comparison_rows(comparison: dict) -> list[dict]:
    seconds = comparison.get("mean_seconds", {})
    return [
        {"reader": row["reader"], "family": family["family"], "correct": family["correct"],
         "fields": family["fields"], "seconds": seconds.get(row["reader"])}
        for row in comparison["summary"]
        for family in row["families"]
    ]


def report(invoices: list[ReadInvoice]) -> list[str]:
    counts = Counter(a.code for r in invoices for a in r.check.anomalies)
    lines = [f"Factures : {len(invoices)}, lignes : {sum(len(r.invoice.lines) for r in invoices)}",
             f"Anomalies : {sum(counts.values())}"]
    lines += [f"  {code} : {count}" for code, count in sorted(counts.items())]
    for r in invoices:
        lines += [f"  {r.file_id} {r.invoice.number} : {a.code} — {a.detail}" for a in r.check.anomalies]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--extracted", type=Path, default=DEFAULT_EXTRACTED)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--reader", choices=READERS, default="vlm")
    parser.add_argument("--dry-run", action="store_true", help="check without writing")
    args = parser.parse_args(argv)

    tariffs = read_quote_workbook(args.workbook).tariffs
    extracted = json.loads(args.extracted.read_text(encoding="utf-8"))
    invoices = read_invoices(extracted, args.reader, tariffs)
    comparison = comparison_rows(json.loads(args.comparison.read_text(encoding="utf-8")))
    print(f"Lecteur : {args.reader}")
    print("\n".join(report(invoices)))
    if args.dry_run:
        return 0

    engine = get_engine()
    if engine is None:
        print("DATABASE_URL absent : rien n'est écrit.", file=sys.stderr)
        return 1
    print(f"Écrit en base : {load_invoices(engine, invoices, comparison)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

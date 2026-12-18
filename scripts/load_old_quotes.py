"""Read the old PDF quotes, check them against the quote tracker and the tariffs, and load them
(run locally, never by the deployed app: pypdf is a development dependency).

Usage:
    python -m scripts.load_old_quotes --dry-run     # read, check and print the report only
    python -m scripts.load_old_quotes               # write into the database (DATABASE_URL from .env)
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from app.db import get_engine
from app.db_load import load_old_quotes
from app.domain.old_quotes import OldQuote, OldQuoteCheck, TrackedQuote, check_old_quote
from app.ingest.old_quotes import read_old_quote
from app.ingest.quotes import QuoteWorkbook, read_quote_workbook
from scripts.load_quotes import DEFAULT_WORKBOOK

DEFAULT_FOLDER = Path("data/raw/3-Donnees-Ateliers-Michel-FICTIF/04-Devis-anciens")


def tracked_quotes(workbook: QuoteWorkbook) -> list[TrackedQuote]:
    return [TrackedQuote(q.number, q.client.name, q.amount_ht, q.vat_rate) for q in workbook.cleaning.quotes]


def check_folder(folder: Path, workbook: QuoteWorkbook) -> list[tuple[OldQuote, OldQuoteCheck]]:
    tracked = tracked_quotes(workbook)
    quotes = [read_old_quote(path) for path in sorted(folder.glob("*.pdf"))]
    return [(quote, check_old_quote(quote, workbook.tariffs, tracked)) for quote in quotes]


def report(checked: list[tuple[OldQuote, OldQuoteCheck]]) -> list[str]:
    counts = Counter(a.code for _, c in checked for a in c.anomalies)
    lines = [f"Devis lus : {len(checked)}, lignes : {sum(len(q.lines) for q, _ in checked)}",
             f"Anomalies : {sum(counts.values())}"]
    lines += [f"  {code} : {count}" for code, count in sorted(counts.items())]
    for quote, check in checked:
        lines += [f"  {quote.file_name} ({quote.number}) : {a.code} — {a.detail}" for a in check.anomalies]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", type=Path, default=DEFAULT_FOLDER)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--dry-run", action="store_true", help="check without writing")
    args = parser.parse_args(argv)

    checked = check_folder(args.folder, read_quote_workbook(args.workbook))
    print("\n".join(report(checked)))
    if args.dry_run:
        return 0

    engine = get_engine()
    if engine is None:
        print("DATABASE_URL absent : rien n'est écrit.", file=sys.stderr)
        return 1
    print(f"Écrit en base : {load_old_quotes(engine, checked)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

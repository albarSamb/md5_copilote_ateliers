"""Clean Bruno's quote workbook and load it into the SQL database (run locally, never by the deployed app).

Usage:
    python -m scripts.load_quotes --dry-run     # read, clean and print the report only
    python -m scripts.load_quotes               # write into the database (DATABASE_URL from .env)
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from app.db import get_engine
from app.db_load import load_quotes
from app.ingest.quotes import QuoteWorkbook, read_quote_workbook

DEFAULT_WORKBOOK = Path("data/raw/3-Donnees-Ateliers-Michel-FICTIF/01-Tableurs-de-Bruno/SUIVI DEVIS 2026 v3 FINAL (2).xlsx")


def report(workbook: QuoteWorkbook) -> list[str]:
    cleaning = workbook.cleaning
    lines = [
        f"Lignes lues : {cleaning.rows_read}",
        f"Devis retenus : {len(cleaning.quotes)}",
        f"Doublons écartés : {len(cleaning.dropped)}",
        f"Lignes rejetées : {len(cleaning.rejected)}",
        f"Tarifs perso : {len(workbook.tariffs)}",
    ]
    lines += [f"  écartée ligne {d.excel_row} ({d.number}) : {d.reason}" for d in cleaning.dropped]
    lines += [f"  rejetée ligne {r.excel_row} ({r.number_source}) : {r.reason}" for r in cleaning.rejected]
    counts = Counter(code for quote in cleaning.quotes for code in quote.anomalies)
    lines.append("Anomalies signalées :" + ("" if counts else " aucune"))
    lines += [f"  {code} : {count}" for code, count in sorted(counts.items())]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--dry-run", action="store_true", help="clean without writing")
    args = parser.parse_args(argv)

    workbook = read_quote_workbook(args.path)
    print("\n".join(report(workbook)))
    if args.dry_run:
        return 0

    engine = get_engine()
    if engine is None:
        print("DATABASE_URL absent : rien n'est écrit.", file=sys.stderr)
        return 1
    print(f"Écrit en base : {load_quotes(engine, workbook)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

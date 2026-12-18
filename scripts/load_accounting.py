"""Clean the accountant's export and load it into the SQL database (run locally, never by the deployed app).

Usage:
    python -m scripts.load_accounting --dry-run     # read, clean and print the report only
    python -m scripts.load_accounting               # write into the database (DATABASE_URL from .env)
"""

import argparse
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from app.db import get_engine
from app.db_load import load_accounting
from app.domain.accounting import SALES, AccountingResult
from app.ingest.accounting import read_accounting

DEFAULT_EXPORT = Path("data/raw/3-Donnees-Ateliers-Michel-FICTIF/02-Comptabilite/export_compta_2026_cabinet.csv")


def report(accounting: AccountingResult) -> list[str]:
    entries = accounting.entries
    journals = Counter(entry.journal for entry in entries)
    clean_sales = [e for e in entries if e.journal == SALES and not e.anomalies and e.credit is not None]
    lines = [
        f"Lignes lues : {accounting.rows_read}",
        f"Écritures retenues : {len(entries)} ({', '.join(f'{j} {n}' for j, n in sorted(journals.items()))})",
        f"Lignes rejetées : {len(accounting.rejected)}",
    ]
    lines += [f"  rejetée ligne {r.line} : {r.reason}" for r in accounting.rejected]
    flagged = [e for e in entries if e.anomalies]
    counts = Counter(code for e in entries for code in e.anomalies)
    lines.append(f"Écritures en anomalie (exclues des sommes) : {len(flagged)}")
    lines += [f"  {code} : {count}" for code, count in sorted(counts.items())]
    total = sum((e.credit for e in clean_sales), Decimal(0))
    lines.append(f"Ventes sans anomalie : {len(clean_sales)}, {total} €")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=DEFAULT_EXPORT)
    parser.add_argument("--dry-run", action="store_true", help="clean without writing")
    args = parser.parse_args(argv)

    accounting = read_accounting(args.path)
    print("\n".join(report(accounting)))
    if args.dry_run:
        return 0

    engine = get_engine()
    if engine is None:
        print("DATABASE_URL absent : rien n'est écrit.", file=sys.stderr)
        return 1
    print(f"Écrit en base : {load_accounting(engine, accounting)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

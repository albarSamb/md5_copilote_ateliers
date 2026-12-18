"""Clean Bruno's installation planning and load it into the SQL database (run locally, never by the deployed app).

Usage:
    python -m scripts.load_planning --dry-run   # read, clean and print the report only
    python -m scripts.load_planning             # write into the database (DATABASE_URL from .env)
"""

import argparse
import sys
from pathlib import Path

from app.db import get_engine
from app.db_load import load_planning
from app.domain.planning import PlanningResult
from app.ingest.planning import read_planning
from app.ingest.quotes import read_quote_workbook
from scripts.load_quotes import DEFAULT_WORKBOOK as DEFAULT_QUOTE_WORKBOOK

DEFAULT_PLANNING = Path("data/raw/3-Donnees-Ateliers-Michel-FICTIF/01-Tableurs-de-Bruno/planning poses 2026.xlsx")


def report(planning: PlanningResult) -> list[str]:
    installs = planning.installs
    lines = [
        f"Lignes lues : {planning.rows_read}",
        f"Poses retenues : {len(installs)}",
        f"Lignes rejetées : {len(planning.rejected)}",
    ]
    lines += [f"  rejetée ligne {r.excel_row} : {r.reason}" for r in planning.rejected]
    if installs:
        dates = [i.install_date for i in installs]
        lines += [
            f"Période : {min(dates).isoformat()} → {max(dates).isoformat()}",
            f"Heures réelles absentes : {sum(i.actual_hours is None for i in installs)}",
            f"Ouvrages hors tarifs perso : {sum(i.tariff_ref is None for i in installs)}",
        ]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=DEFAULT_PLANNING)
    parser.add_argument("--quotes", type=Path, default=DEFAULT_QUOTE_WORKBOOK, help="workbook with « tarifs perso »")
    parser.add_argument("--dry-run", action="store_true", help="clean without writing")
    args = parser.parse_args(argv)

    planning = read_planning(args.path, read_quote_workbook(args.quotes).tariffs)
    print("\n".join(report(planning)))
    if args.dry_run:
        return 0

    engine = get_engine()
    if engine is None:
        print("DATABASE_URL absent : rien n'est écrit.", file=sys.stderr)
        return 1
    print(f"Écrit en base : {load_planning(engine, planning)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

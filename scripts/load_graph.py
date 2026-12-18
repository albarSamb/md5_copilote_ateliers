"""Load the referential workbook into Neo4j (run locally, never by the deployed app).

Usage:
    python -m scripts.load_graph --dry-run      # read and validate only
    python -m scripts.load_graph                # write into Neo4j (settings from .env)
"""

import argparse
import sys
from pathlib import Path

from app.config import get_settings
from app.graph.loader import load_catalog
from app.graph.neo4j_client import close_driver, get_driver
from app.ingest.excel import read_sheet
from app.ingest.referentiel import SHEETS, Catalog, catalog_from_sheets

DEFAULT_WORKBOOK = Path("data/raw/2-Referentiels-Ateliers-Michel.xlsx")


def read_catalog(path: Path) -> Catalog:
    return catalog_from_sheets({name: read_sheet(path, name) for name in SHEETS})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--dry-run", action="store_true", help="validate without writing")
    args = parser.parse_args(argv)

    catalog = read_catalog(args.path)
    print(
        f"Lu : {len(catalog.products)} produits, {len(catalog.agreements)} accords, "
        f"{len(catalog.vat_rules)} règles TVA, {len(catalog.surcharges)} majorations"
    )
    if args.dry_run:
        return 0

    database = get_settings().neo4j_database
    driver = get_driver()
    try:
        counts = load_catalog(
            lambda query, params: driver.execute_query(query, params, database_=database),
            catalog,
        )
    finally:
        close_driver()
    print(f"Écrit dans Neo4j : {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

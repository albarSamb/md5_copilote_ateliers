"""Link clients, quotes, sites and invoices to the catalogue in Neo4j, from the rows in Postgres
(run locally, never by the deployed app).

Usage:
    python -m scripts.load_graph_links --dry-run    # read and report only
    python -m scripts.load_graph_links              # replace the linked nodes in Neo4j
    python -m scripts.load_graph_links --queries    # print the three cross queries (read only)
"""

import argparse
import sys
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.config import get_settings
from app.db import get_engine
from app.db_load import clients, devis, devis_lignes, facture_lignes, factures_fournisseurs, poses, tarifs_perso
from app.domain.graph_links import ARTICLE_TO_PRODUCT, GraphLinks, build_links, unknown_products
from app.graph.cross_queries import Neo4jCrossRepository
from app.graph.links_loader import LINK_CONSTRAINTS, counts, load_links
from app.graph.neo4j_client import close_driver, get_driver

# Agreements ending within this horizon count as a risk for open quotes.
AGREEMENT_HORIZON_DAYS = 30

_COLUMNS = {
    "clients": (clients, ("cle", "nom", "type")),
    "quotes": (devis, ("numero", "client_cle", "date_devis", "montant_ht", "statut")),
    "quote_lines": (devis_lignes, ("numero", "position", "ref_tarif")),
    "tariffs": (tarifs_perso, ("ref", "designation", "prix_achat_ht", "fournisseur")),
    "poses": (poses, ("client_cle", "client_nom", "ville", "ref_tarif", "heures_prevues", "heures_reelles")),
    "invoices": (factures_fournisseurs, ("fichier", "fournisseur", "numero", "date_facture", "total_ht")),
    "invoice_lines": (facture_lignes, ("fichier", "ref_tarif", "quantite", "prix_unitaire_ht", "ecart_pct")),
}

_ORDER = {
    "clients": ("cle",),
    "quotes": ("numero",),
    "quote_lines": ("numero", "position"),
    "tariffs": ("ref",),
    "poses": ("ligne_excel",),
    "invoices": ("fichier",),
    "invoice_lines": ("fichier", "position"),
}


def read_rows(engine: Engine) -> dict[str, list[dict]]:
    """Rows needed by build_links, in a stable order so two loads give the same graph."""
    rows: dict[str, list[dict]] = {}
    with engine.connect() as connection:
        for name, (table, columns) in _COLUMNS.items():
            query = select(*(table.c[column] for column in columns)).order_by(
                *(table.c[column] for column in _ORDER[name])
            )
            rows[name] = [dict(row._mapping) for row in connection.execute(query)]
    return rows


def report(links: GraphLinks) -> list[str]:
    lines = [f"{name} : {count}" for name, count in counts(links).items()]
    lines += [f"  écarté — {message}" for message in links.skipped]
    return lines


def catalogue_refs(driver, database: str) -> list[str]:
    result = driver.execute_query("MATCH (p:Produit) RETURN p.ref AS ref", {}, database_=database)
    return [record["ref"] for record in result.records]


def print_queries(repository: Neo4jCrossRepository, today: date) -> None:
    until = today + timedelta(days=AGREEMENT_HORIZON_DAYS)
    print(f"1. Devis touchés par un accord inactif ou qui finit avant le {until:%d/%m/%Y}")
    for row in repository.agreement_risks(until):
        state = "inactif" if not row["active"] else f"fin {row['end_date']:%d/%m/%Y}"
        print(f"   {row['supplier']} ({state}) : {row['quote']} {row['client']} [{row['status']}] "
              f"{row['article']} → {row['product']}")
    print("2. Articles facturés au-dessus du tarif, et chantiers concernés")
    for row in repository.overpriced_invoices():
        print(f"   {row['distributor']} {row['number']} ({row['invoice']}) : {row['article']} "
              f"+{row['gap_pct']} % — chantiers : {', '.join(row['sites']) or 'aucun'}")
    print("3. Poses plus longues que prévu")
    for row in repository.pose_overruns():
        print(f"   {row['client']} ({row['city']}) : {row['article']} → {row['product']} "
              f"{row['planned_hours']} h prévues, {row['actual_hours']} h réelles (+{row['overrun_hours']} h)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="read and report without writing")
    mode.add_argument("--queries", action="store_true", help="print the cross queries only")
    args = parser.parse_args(argv)

    database = get_settings().neo4j_database
    driver = get_driver()
    if driver is None:
        print("NEO4J_URI absent : rien n'est lu ni écrit.", file=sys.stderr)
        return 1
    try:
        if args.queries:
            print_queries(Neo4jCrossRepository(driver, database), date.today())
            return 0

        engine = get_engine()
        if engine is None:
            print("DATABASE_URL absent : rien n'est lu ni écrit.", file=sys.stderr)
            return 1
        links = build_links(**read_rows(engine))
        print("\n".join(report(links)))

        missing = unknown_products(ARTICLE_TO_PRODUCT, catalogue_refs(driver, database))
        if missing:
            print(f"Produits absents du catalogue : {', '.join(missing)}. Rien n'est écrit.", file=sys.stderr)
            return 1
        if args.dry_run:
            return 0

        for statement in LINK_CONSTRAINTS:
            driver.execute_query(statement, {}, database_=database)
        with driver.session(database=database) as session:
            written = session.execute_write(
                lambda tx: load_links(lambda query, params: tx.run(query, params).consume(), links)
            )
        print(f"Écrit dans Neo4j : {written}")
        return 0
    finally:
        close_driver()


if __name__ == "__main__":
    sys.exit(main())

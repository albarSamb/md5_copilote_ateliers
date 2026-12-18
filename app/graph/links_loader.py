"""Step 12: write clients, quotes, sites, invoices and Bruno's articles into the graph.

These nodes are derived from Postgres only, so a load replaces them all: run inside one
transaction, a failure leaves the previous graph intact. Catalogue nodes are never touched.
"""

from collections.abc import Callable

from app.domain.graph_links import GraphLinks

RunQuery = Callable[[str, dict], None]

LINK_LABELS = ("Client", "Devis", "Article", "Distributeur", "Chantier", "Facture")

# Schema changes cannot share a transaction with writes: run these first, on their own.
LINK_CONSTRAINTS = (
    "CREATE CONSTRAINT client_cle IF NOT EXISTS FOR (n:Client) REQUIRE n.cle IS UNIQUE",
    "CREATE CONSTRAINT devis_numero IF NOT EXISTS FOR (n:Devis) REQUIRE n.numero IS UNIQUE",
    "CREATE CONSTRAINT article_ref IF NOT EXISTS FOR (n:Article) REQUIRE n.ref IS UNIQUE",
    "CREATE CONSTRAINT distributeur_nom IF NOT EXISTS FOR (n:Distributeur) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT chantier_cle IF NOT EXISTS FOR (n:Chantier) REQUIRE n.cle IS UNIQUE",
    "CREATE CONSTRAINT facture_fichier IF NOT EXISTS FOR (n:Facture) REQUIRE n.fichier IS UNIQUE",
)

DELETE_LINKED = """
MATCH (n)
WHERE n:Client OR n:Devis OR n:Article OR n:Distributeur OR n:Chantier OR n:Facture
DETACH DELETE n
"""

ARTICLES = """
UNWIND $rows AS row
MERGE (a:Article {ref: row.ref})
SET a.designation = row.designation, a.prix_achat_ht = row.purchase_price_ht
FOREACH (_ IN CASE WHEN row.distributor IS NULL THEN [] ELSE [1] END |
  MERGE (d:Distributeur {nom: row.distributor})
  MERGE (a)-[:ACHETE_CHEZ]->(d))
WITH a, row
OPTIONAL MATCH (p:Produit {ref: row.product_ref})
FOREACH (_ IN CASE WHEN p IS NULL THEN [] ELSE [1] END | MERGE (a)-[:CORRESPOND_A]->(p))
"""

CLIENTS = """
UNWIND $rows AS row
MERGE (c:Client {cle: row.key})
SET c.nom = row.name, c.type = row.type
"""

QUOTES = """
UNWIND $rows AS row
MATCH (c:Client {cle: row.client_key})
MERGE (d:Devis {numero: row.number})
SET d.date = row.date, d.montant_ht = row.amount_ht, d.statut = row.status
MERGE (d)-[:POUR]->(c)
"""

QUOTE_ARTICLES = """
UNWIND $rows AS row
MATCH (d:Devis {numero: row.number}), (a:Article {ref: row.ref})
MERGE (d)-[r:PREVOIT]->(a)
SET r.lignes = row.lines
"""

SITES = """
UNWIND $rows AS row
MATCH (c:Client {cle: row.client_key})
MERGE (s:Chantier {cle: row.key})
SET s.ville = row.city
MERGE (s)-[:CHEZ]->(c)
"""

SITE_ARTICLES = """
UNWIND $rows AS row
MATCH (s:Chantier {cle: row.site_key}), (a:Article {ref: row.ref})
MERGE (s)-[r:POSE]->(a)
SET r.poses = row.poses, r.heures_prevues = row.planned_hours,
    r.heures_prevues_mesurees = row.measured_planned_hours, r.heures_reelles = row.actual_hours
"""

INVOICES = """
UNWIND $rows AS row
MERGE (f:Facture {fichier: row.file})
SET f.numero = row.number, f.date = row.date, f.total_ht = row.total_ht
WITH f, row
OPTIONAL MATCH (d:Distributeur {nom: row.distributor})
FOREACH (_ IN CASE WHEN d IS NULL THEN [] ELSE [1] END | MERGE (f)-[:EMISE_PAR]->(d))
"""

INVOICE_ARTICLES = """
UNWIND $rows AS row
MATCH (f:Facture {fichier: row.file}), (a:Article {ref: row.ref})
MERGE (f)-[r:FACTURE]->(a)
SET r.quantite = row.quantity, r.prix_unitaire_max_ht = row.max_unit_price_ht,
    r.ecart_max_pct = row.max_gap_pct
"""


def load_links(run: RunQuery, links: GraphLinks) -> dict[str, int]:
    """Replace the linked nodes. Order matters: each step matches nodes written before it."""
    run(DELETE_LINKED, {})
    for query, rows in (
        (ARTICLES, links.articles),
        (CLIENTS, links.clients),
        (QUOTES, links.quotes),
        (QUOTE_ARTICLES, links.quote_articles),
        (SITES, links.sites),
        (SITE_ARTICLES, links.site_articles),
        (INVOICES, links.invoices),
        (INVOICE_ARTICLES, links.invoice_articles),
    ):
        run(query, {"rows": rows})
    return counts(links)


def counts(links: GraphLinks) -> dict[str, int]:
    return {
        "clients": len(links.clients),
        "devis": len(links.quotes),
        "devis_articles": len(links.quote_articles),
        "articles": len(links.articles),
        "articles_au_catalogue": sum(1 for row in links.articles if row["product_ref"]),
        "chantiers": len(links.sites),
        "chantiers_articles": len(links.site_articles),
        "factures": len(links.invoices),
        "factures_articles": len(links.invoice_articles),
        "ecartes": len(links.skipped),
    }

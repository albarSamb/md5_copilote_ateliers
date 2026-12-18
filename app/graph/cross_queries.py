"""Step 12: questions that need the whole graph (catalogue + quotes, sites and invoices)."""

from datetime import date

from app.config import get_settings
from app.dashboard_queries import OPEN_STATUSES
from app.domain.invoices import PRICE_GAP_RATIO
from app.graph.neo4j_client import get_driver

# Same threshold as the invoice alert of step 9.
DEFAULT_MIN_GAP_PCT = float(PRICE_GAP_RATIO * 100)

# Open quotes (or without status) whose articles come from a manufacturer whose agreement is
# inactive or ends by $until. Signed and lost quotes are left out: nothing to renegotiate there.
AGREEMENT_RISKS = """
MATCH (d:Devis)-[:PREVOIT]->(a:Article)-[:CORRESPOND_A]->(p:Produit)-[:FOURNI_PAR]->(f:Fournisseur)
      -[:A_NEGOCIE]->(ac:AccordCadre)
WHERE (ac.actif = false OR ac.date_fin <= $until)
  AND (d.statut IS NULL OR d.statut IN $open_statuses)
MATCH (d)-[:POUR]->(c:Client)
RETURN f.nom AS supplier, ac.actif AS active, ac.date_fin AS end_date, c.nom AS client,
       d.numero AS quote, d.statut AS status, a.ref AS article, p.ref AS product
ORDER BY end_date, supplier, quote, article
"""

# Articles invoiced above Bruno's tariff, with the sites where they are installed.
OVERPRICED_INVOICES = """
MATCH (fa:Facture)-[l:FACTURE]->(a:Article)
WHERE l.ecart_max_pct > $min_gap_pct
OPTIONAL MATCH (fa)-[:EMISE_PAR]->(dist:Distributeur)
OPTIONAL MATCH (s:Chantier)-[:POSE]->(a)
OPTIONAL MATCH (s)-[:CHEZ]->(c:Client)
WITH dist, fa, a, l, collect(DISTINCT c.nom + coalesce(' (' + s.ville + ')', '')) AS sites
RETURN dist.nom AS distributor, fa.fichier AS invoice, fa.numero AS number, a.ref AS article,
       l.ecart_max_pct AS gap_pct, sites
ORDER BY gap_pct DESC, invoice, article
"""

# Sites where an article took longer than planned, on poses whose real hours are known.
POSE_OVERRUNS = """
MATCH (s:Chantier)-[r:POSE]->(a:Article), (s)-[:CHEZ]->(c:Client)
WHERE r.heures_reelles IS NOT NULL AND r.heures_reelles > r.heures_prevues_mesurees
OPTIONAL MATCH (a)-[:CORRESPOND_A]->(p:Produit)
RETURN a.ref AS article, p.ref AS product, c.nom AS client, s.ville AS city,
       r.heures_prevues_mesurees AS planned_hours, r.heures_reelles AS actual_hours,
       r.heures_reelles - r.heures_prevues_mesurees AS overrun_hours
ORDER BY overrun_hours DESC, client, article
"""


class Neo4jCrossRepository:
    def __init__(self, driver=None, database: str | None = None) -> None:
        self._driver = driver or get_driver()
        self._database = database or get_settings().neo4j_database

    def _records(self, query: str, **params) -> list[dict]:
        result = self._driver.execute_query(query, params, database_=self._database)
        return [record.data() for record in result.records]

    def agreement_risks(self, until: date) -> list[dict]:
        records = self._records(AGREEMENT_RISKS, until=until, open_statuses=list(OPEN_STATUSES))
        for record in records:
            # Neo4j returns its own Date type: convert to a Python date.
            if record["end_date"] is not None:
                record["end_date"] = record["end_date"].to_native()
        return records

    def overpriced_invoices(self, min_gap_pct: float = DEFAULT_MIN_GAP_PCT) -> list[dict]:
        return self._records(OVERPRICED_INVOICES, min_gap_pct=min_gap_pct)

    def pose_overruns(self) -> list[dict]:
        return self._records(POSE_OVERRUNS)

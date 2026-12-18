"""Read access to the referential graph. Keys are renamed to English in Cypher."""

from typing import Protocol

from app.config import get_settings
from app.graph.neo4j_client import get_driver

_PRODUCT_FIELDS = """
p.ref AS ref, p.designation AS designation, p.dimensions AS dimensions,
c.nom AS category, f.nom AS supplier,
p.prix_achat_ht AS purchase_price_ht, p.coef_marge AS margin_coef,
p.prix_vente_base_ht AS base_sale_price_ht, p.temps_pose_h AS install_hours,
p.taux_horaire_ht AS hourly_rate_ht, p.perf_valeur AS perf_value,
p.perf_indicateur AS perf_indicator, p.source AS source
"""

SEARCH_PRODUCTS = f"""
MATCH (p:Produit)-[:APPARTIENT_A]->(c:Categorie), (p)-[:FOURNI_PAR]->(f:Fournisseur)
WHERE $q = ''
   OR toLower(p.ref) CONTAINS toLower($q)
   OR toLower(p.designation) CONTAINS toLower($q)
   OR toLower(c.nom) CONTAINS toLower($q)
   OR toLower(f.nom) CONTAINS toLower($q)
RETURN {_PRODUCT_FIELDS}
ORDER BY p.ref
LIMIT $limit
"""

GET_PRODUCT = f"""
MATCH (p:Produit)-[:APPARTIENT_A]->(c:Categorie), (p)-[:FOURNI_PAR]->(f:Fournisseur)
WHERE toUpper(p.ref) = toUpper($ref)
RETURN {_PRODUCT_FIELDS}
"""

GET_VAT_RULE = """
MATCH (r:RegleTVA {code: $code})
RETURN r.code AS code, r.libelle AS label, r.taux AS rate,
       r.mention AS mention, r.source AS source
"""

LIST_AGREEMENTS = """
MATCH (f:Fournisseur)-[:A_NEGOCIE]->(a:AccordCadre)
RETURN f.nom AS supplier, a.actif AS active, a.remise_pct AS discount_pct,
       a.date_fin AS end_date
ORDER BY f.nom
"""


class CatalogRepository(Protocol):
    def search_products(self, query: str, limit: int) -> list[dict]: ...
    def get_product(self, ref: str) -> dict | None: ...
    def get_vat_rule(self, code: str) -> dict | None: ...
    def list_agreements(self) -> list[dict]: ...


class Neo4jCatalogRepository:
    def __init__(self, driver=None, database: str | None = None) -> None:
        self._driver = driver or get_driver()
        self._database = database or get_settings().neo4j_database

    def _records(self, query: str, **params) -> list[dict]:
        result = self._driver.execute_query(query, params, database_=self._database)
        return [record.data() for record in result.records]

    def search_products(self, query: str, limit: int) -> list[dict]:
        return self._records(SEARCH_PRODUCTS, q=query.strip(), limit=limit)

    def get_product(self, ref: str) -> dict | None:
        records = self._records(GET_PRODUCT, ref=ref.strip())
        return records[0] if records else None

    def get_vat_rule(self, code: str) -> dict | None:
        records = self._records(GET_VAT_RULE, code=code)
        return records[0] if records else None

    def list_agreements(self) -> list[dict]:
        records = self._records(LIST_AGREEMENTS)
        for record in records:
            # Neo4j returns its own Date type: convert to a Python date.
            record["end_date"] = record["end_date"].to_native()
        return records

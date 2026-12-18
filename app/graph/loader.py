"""Write the catalog into Neo4j. Idempotent: MERGE on business keys, safe to re-run."""

from collections.abc import Callable
from decimal import Decimal

from app.domain.catalog import Product
from app.domain.text import normalize
from app.domain.vat import CATEGORY_THRESHOLD, STANDARD_RULE
from app.ingest.referentiel import Catalog

RunQuery = Callable[[str, dict], None]

CONSTRAINTS = (
    "CREATE CONSTRAINT produit_ref IF NOT EXISTS FOR (n:Produit) REQUIRE n.ref IS UNIQUE",
    "CREATE CONSTRAINT categorie_nom IF NOT EXISTS FOR (n:Categorie) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT fournisseur_nom IF NOT EXISTS FOR (n:Fournisseur) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT accord_fournisseur IF NOT EXISTS "
    "FOR (n:AccordCadre) REQUIRE n.fournisseur IS UNIQUE",
    "CREATE CONSTRAINT regle_tva_code IF NOT EXISTS FOR (n:RegleTVA) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT majoration_code IF NOT EXISTS FOR (n:Majoration) REQUIRE n.code IS UNIQUE",
)

# Old relationships are deleted first, so a product moved to another category is not left
# attached to both.
PRODUCTS_QUERY = """
UNWIND $rows AS row
MERGE (p:Produit {ref: row.ref})
SET p += row.props
WITH p, row
OPTIONAL MATCH (p)-[old:APPARTIENT_A|FOURNI_PAR]->()
DELETE old
WITH DISTINCT p, row
MERGE (c:Categorie {nom: row.category})
MERGE (f:Fournisseur {nom: row.supplier})
MERGE (p)-[:APPARTIENT_A]->(c)
MERGE (p)-[:FOURNI_PAR]->(f)
"""

AGREEMENTS_QUERY = """
UNWIND $rows AS row
MERGE (f:Fournisseur {nom: row.supplier})
MERGE (a:AccordCadre {fournisseur: row.supplier})
SET a.actif = row.active, a.remise_pct = row.discount_pct, a.date_fin = row.end_date
MERGE (f)-[:A_NEGOCIE]->(a)
"""

VAT_RULES_QUERY = """
UNWIND $rows AS row
MERGE (r:RegleTVA {code: row.code})
SET r += row.props
WITH r, row
OPTIONAL MATCH (r)-[old:S_APPLIQUE_A]->()
DELETE old
WITH DISTINCT r, row
UNWIND row.categories AS category
MERGE (c:Categorie {nom: category})
MERGE (r)-[:S_APPLIQUE_A]->(c)
"""

SURCHARGES_QUERY = """
UNWIND $rows AS row
MERGE (m:Majoration {code: row.code})
SET m += row.props
"""


def _num(value: Decimal | None) -> float | None:
    # The Neo4j driver has no Decimal type; the API converts back to Decimal when reading.
    return None if value is None else float(value)


def _product_row(product: Product) -> dict:
    return {
        "ref": product.ref,
        "category": product.category,
        "supplier": product.supplier,
        "props": {
            "designation": product.designation,
            "dimensions": product.dimensions,
            "prix_achat_ht": _num(product.purchase_price_ht),
            "coef_marge": _num(product.margin_coef),
            "prix_vente_base_ht": _num(product.base_sale_price_ht),
            "temps_pose_h": _num(product.install_hours),
            "taux_horaire_ht": _num(product.hourly_rate_ht),
            "perf_valeur": _num(product.perf_value),
            "perf_indicateur": product.perf_indicator,
            "source": product.source,
            # Accent- and case-free text, so search does not depend on how Bruno types.
            "texte_recherche": normalize(
                " ".join(filter(None, [product.ref, product.designation, product.category, product.supplier]))
            ),
        },
    }


def rule_categories() -> dict[str, list[str]]:
    """Category each VAT rule primarily applies to (fallback rules are applied in code)."""
    mapping: dict[str, list[str]] = {}
    for category, threshold in CATEGORY_THRESHOLD.items():
        code = STANDARD_RULE if threshold is None else threshold.rule_code
        mapping.setdefault(code, []).append(category)
    return mapping


def load_catalog(run: RunQuery, catalog: Catalog) -> dict[str, int]:
    for statement in CONSTRAINTS:
        run(statement, {})

    categories_by_rule = rule_categories()
    run(PRODUCTS_QUERY, {"rows": [_product_row(product) for product in catalog.products]})
    run(
        AGREEMENTS_QUERY,
        {
            "rows": [
                {
                    "supplier": agreement.supplier,
                    "active": agreement.active,
                    "discount_pct": _num(agreement.discount_pct),
                    "end_date": agreement.end_date,
                }
                for agreement in catalog.agreements
            ]
        },
    )
    run(
        VAT_RULES_QUERY,
        {
            "rows": [
                {
                    "code": rule.code,
                    "categories": categories_by_rule.get(rule.code, []),
                    "props": {
                        "libelle": rule.label,
                        "condition": rule.condition,
                        "seuil": rule.threshold,
                        "taux": _num(rule.rate),
                        "mention": rule.mention,
                        "source": rule.source,
                    },
                }
                for rule in catalog.vat_rules
            ]
        },
    )
    run(
        SURCHARGES_QUERY,
        {
            "rows": [
                {
                    "code": surcharge.code,
                    "props": {
                        "libelle": surcharge.label,
                        "condition": surcharge.condition,
                        "pct_temps_pose": _num(surcharge.install_time_pct),
                        "mention": surcharge.mention,
                        "source": surcharge.source,
                    },
                }
                for surcharge in catalog.surcharges
            ]
        },
    )
    return {
        "produits": len(catalog.products),
        "accords": len(catalog.agreements),
        "regles_tva": len(catalog.vat_rules),
        "majorations": len(catalog.surcharges),
    }

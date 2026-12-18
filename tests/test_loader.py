"""The loader is tested with a recording double: no real Neo4j call."""

import re

from app.graph.loader import CONSTRAINTS, load_catalog, rule_categories
from app.ingest.referentiel import Catalog, catalog_from_sheets
from tests.test_referentiel_ingest import _sheets


class RecordingRun:
    def __init__(self):
        self.calls = []

    def __call__(self, query, params):
        self.calls.append((query, params))


def test_load_catalog_creates_constraints_before_writing():
    run = RecordingRun()

    load_catalog(run, catalog_from_sheets(_sheets()))

    queries = [query for query, _ in run.calls]
    assert queries[: len(CONSTRAINTS)] == list(CONSTRAINTS)
    assert all("IF NOT EXISTS" in query for query in CONSTRAINTS)


def test_load_catalog_only_merges_nodes():
    run = RecordingRun()

    load_catalog(run, catalog_from_sheets(_sheets()))

    # CREATE of a node would duplicate data on re-run; constraints are the only CREATE.
    writes = [query for query, _ in run.calls if query not in CONSTRAINTS]
    assert writes
    assert not any(re.search(r"\bCREATE\b", query) for query in writes)


def test_load_catalog_sends_numbers_as_floats_and_returns_counts():
    run = RecordingRun()

    counts = load_catalog(run, catalog_from_sheets(_sheets()))

    product_rows = next(params["rows"] for query, params in run.calls if "Produit" in query and "rows" in params)
    assert product_rows[0]["ref"] == "KL-FEN-ALU-01"
    assert product_rows[0]["props"]["prix_achat_ht"] == 420.0
    assert product_rows[0]["props"]["perf_indicateur"] == "Uw"
    assert product_rows[0]["props"]["texte_recherche"] == (
        "kl fen alu 01 fenetre 2 vantaux ouvrant cache kl air fenetres alu k line"
    )
    assert counts == {"produits": 1, "accords": 1, "regles_tva": 6, "majorations": 1}


def test_load_catalog_accepts_empty_catalog():
    run = RecordingRun()

    counts = load_catalog(run, Catalog(products=[], agreements=[], vat_rules=[], surcharges=[]))

    assert counts == {"produits": 0, "accords": 0, "regles_tva": 0, "majorations": 0}


def test_rule_categories_links_each_rule_to_its_categories():
    mapping = rule_categories()

    assert sorted(mapping["RGE-FEN-01"]) == ["Fenêtres Alu", "Fenêtres Bois", "Fenêtres PVC"]
    assert mapping["RGE-VOLET-04"] == ["Volets Roulants"]
    assert mapping["TVA-NEUF-AGENC-06"] == ["Agencement sur mesure"]
    assert "TVA-RENO-STD-05" not in mapping

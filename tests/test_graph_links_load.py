"""Step 12c: Cypher writer, cross queries and load script, with doubles (no real Neo4j)."""

import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from neo4j.time import Date
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from app.db_load import clients, create_schema, devis, devis_lignes, poses, tarifs_perso
from app.domain.graph_links import GraphLinks, build_links
from app.graph.cross_queries import (
    AGREEMENT_RISKS,
    DEFAULT_MIN_GAP_PCT,
    OVERPRICED_INVOICES,
    POSE_OVERRUNS,
    Neo4jCrossRepository,
)
from app.graph.links_loader import DELETE_LINKED, LINK_CONSTRAINTS, LINK_LABELS, load_links
from scripts import load_graph_links

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

CATALOGUE_LABELS = ("Produit", "Categorie", "Fournisseur", "AccordCadre", "RegleTVA", "Majoration")


class RecordingRun:
    def __init__(self):
        self.calls = []

    def __call__(self, query, params):
        self.calls.append((query, params))


class FakeRecord:
    def __init__(self, data):
        self._data = data

    def data(self):
        return dict(self._data)

    def __getitem__(self, key):
        return self._data[key]


class FakeDriver:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def execute_query(self, query, params, database_):
        self.calls.append((query, params, database_))
        return SimpleNamespace(records=[FakeRecord(row) for row in self.rows])


def _links():
    return build_links(
        clients=[{"cle": "dupont", "nom": "Dupont", "type": "particulier"}],
        quotes=[{"numero": "D2026-001", "client_cle": "dupont", "date_devis": date(2026, 1, 5),
                 "montant_ht": Decimal("1000"), "statut": "signe"}],
        quote_lines=[{"numero": "D2026-001", "position": 1, "ref_tarif": "FEN-PVC-2V"}],
        tariffs=[{"ref": "FEN-PVC-2V", "designation": "Fenêtre PVC 2 vantaux",
                  "prix_achat_ht": Decimal("379.44"), "fournisseur": "FenêtrAlu"}],
        poses=[{"client_cle": "dupont", "client_nom": "Dupont", "ville": "Angers", "ref_tarif": "FEN-PVC-2V",
                "heures_prevues": Decimal("4"), "heures_reelles": Decimal("5")}],
        invoices=[{"fichier": "f.jpg", "fournisseur": "FENÊTRALU SAS", "numero": "FA-1",
                   "date_facture": date(2026, 3, 2), "total_ht": Decimal("400")}],
        invoice_lines=[{"fichier": "f.jpg", "ref_tarif": "FEN-PVC-2V", "quantite": Decimal("1"),
                        "prix_unitaire_ht": Decimal("400"), "ecart_pct": Decimal("5.4")}],
    )


# ---------- Writer ----------


def test_load_links_deletes_linked_nodes_first_then_writes_every_list():
    run = RecordingRun()

    counts = load_links(run, _links())

    assert run.calls[0] == (DELETE_LINKED, {})
    assert len(run.calls) == 9
    assert all(params == {"rows": params["rows"]} for _, params in run.calls[1:])
    assert counts == {
        "clients": 1, "devis": 1, "devis_articles": 1, "articles": 1, "articles_au_catalogue": 1,
        "chantiers": 1, "chantiers_articles": 1, "factures": 1, "factures_articles": 1, "ecartes": 0,
    }


def test_delete_only_targets_linked_labels_never_the_catalogue():
    for label in LINK_LABELS:
        assert f"n:{label}" in DELETE_LINKED
    for label in CATALOGUE_LABELS:
        assert label not in DELETE_LINKED


def test_writes_merge_and_never_create():
    run = RecordingRun()

    load_links(run, _links())

    # CREATE would duplicate nodes on re-run.
    assert not any(re.search(r"\bCREATE\b", query) for query, _ in run.calls)
    # The catalogue is only matched, never merged or modified.
    for query, _ in run.calls:
        for label in CATALOGUE_LABELS:
            assert not re.search(rf"MERGE \(\w+:{label}\b", query)


def test_articles_are_written_before_the_links_that_match_them():
    run = RecordingRun()

    load_links(run, _links())

    queries = [query for query, _ in run.calls]
    first_article_merge = next(i for i, q in enumerate(queries) if "MERGE (a:Article" in q)
    first_article_match = next(i for i, q in enumerate(queries) if "(a:Article {ref: row.ref})" in q and "MATCH" in q
                               and "MERGE (a:Article" not in q)
    assert first_article_merge < first_article_match


def test_load_links_of_an_empty_graph_still_clears_the_old_one():
    run = RecordingRun()

    counts = load_links(run, GraphLinks())

    assert run.calls[0] == (DELETE_LINKED, {})
    assert all(params == {"rows": []} for _, params in run.calls[1:])
    assert set(counts.values()) == {0}


def test_constraints_cover_every_linked_label_and_are_idempotent():
    for label in LINK_LABELS:
        assert any(f"(n:{label})" in statement for statement in LINK_CONSTRAINTS)
    assert all("IF NOT EXISTS" in statement for statement in LINK_CONSTRAINTS)


# ---------- Cross queries ----------


def test_agreement_risks_sends_the_date_and_converts_neo4j_dates():
    driver = FakeDriver([{"supplier": "K-Line", "active": True, "end_date": Date(2026, 12, 31), "client": "Dupont",
                          "quote": "D2026-001", "status": "signe", "article": "BAIE-ALU-240",
                          "product": "KL-BAIE-ALU-02"}])

    rows = Neo4jCrossRepository(driver, "testdb").agreement_risks(date(2027, 1, 17))

    assert driver.calls == [
        (AGREEMENT_RISKS,
         {"until": date(2027, 1, 17), "open_statuses": ["envoye", "relance", "en_attente", "a_refaire"]},
         "testdb")
    ]
    assert rows[0]["end_date"] == date(2026, 12, 31)


def test_agreement_risks_keeps_a_missing_end_date():
    driver = FakeDriver([{"supplier": "Millet", "active": False, "end_date": None}])

    rows = Neo4jCrossRepository(driver, "testdb").agreement_risks(date(2027, 1, 17))

    assert rows[0]["end_date"] is None


def test_agreement_risks_empty_result():
    assert Neo4jCrossRepository(FakeDriver([]), "testdb").agreement_risks(date(2027, 1, 17)) == []


def test_agreement_risks_leave_out_signed_and_lost_quotes():
    assert "d.statut IS NULL OR d.statut IN $open_statuses" in AGREEMENT_RISKS


def test_overpriced_invoices_uses_the_invoice_alert_threshold_by_default():
    driver = FakeDriver([])

    Neo4jCrossRepository(driver, "testdb").overpriced_invoices()

    assert DEFAULT_MIN_GAP_PCT == 5.0
    assert driver.calls == [(OVERPRICED_INVOICES, {"min_gap_pct": 5.0}, "testdb")]


def test_pose_overruns_returns_records_as_dicts():
    driver = FakeDriver([{"article": "FEN-PVC-2V", "overrun_hours": 1.0}])

    rows = Neo4jCrossRepository(driver, "testdb").pose_overruns()

    assert driver.calls == [(POSE_OVERRUNS, {}, "testdb")]
    assert rows == [{"article": "FEN-PVC-2V", "overrun_hours": 1.0}]


def test_overrun_query_only_counts_poses_with_real_hours():
    assert "r.heures_reelles IS NOT NULL" in POSE_OVERRUNS
    assert "r.heures_prevues_mesurees" in POSE_OVERRUNS


# ---------- Script ----------


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    create_schema(engine)
    return engine


def test_read_rows_gives_build_links_its_inputs_in_a_stable_order(engine):
    with engine.begin() as connection:
        connection.execute(insert(clients), [{"cle": "dupont", "nom": "Dupont", "type": "particulier"}])
        connection.execute(insert(tarifs_perso), [
            {"ref": "VR-ELEC", "designation": "Volet", "prix_achat_ht": Decimal("306.90"),
             "prix_vente_approx": False, "fournisseur": "FenêtrAlu"},
            {"ref": "FEN-PVC-2V", "designation": "Fenêtre", "prix_achat_ht": Decimal("379.44"),
             "prix_vente_approx": False, "fournisseur": "FenêtrAlu"},
        ])
        connection.execute(insert(devis), [{"numero": "D2026-001", "numero_source": "D1", "client_cle": "dupont",
                                            "rge_mentionne": False, "relances": 0, "ligne_excel": 2}])
        connection.execute(insert(devis_lignes), [
            {"numero": "D2026-001", "position": 2, "designation": "Volet", "ref_tarif": "VR-ELEC"},
            {"numero": "D2026-001", "position": 1, "designation": "Fenêtre", "ref_tarif": "FEN-PVC-2V"},
        ])
        connection.execute(insert(poses), [{"ligne_excel": 3, "semaine": 1, "jour": 1, "date_pose": date(2026, 1, 5),
                                            "jour_source": "lun", "equipe": "A", "equipe_source": "A",
                                            "client_cle": "dupont", "client_nom": "Dupont", "ville": "Angers",
                                            "ref_tarif": "FEN-PVC-2V", "heures_prevues": Decimal("4")}])

    rows = load_graph_links.read_rows(engine)

    assert set(rows) == {"clients", "quotes", "quote_lines", "tariffs", "poses", "invoices", "invoice_lines"}
    assert [row["ref"] for row in rows["tariffs"]] == ["FEN-PVC-2V", "VR-ELEC"]
    assert [row["position"] for row in rows["quote_lines"]] == [1, 2]
    assert rows["invoices"] == []
    links = build_links(**rows)
    assert len(links.quote_articles) == 2
    assert links.sites == [{"key": "dupont|Angers", "client_key": "dupont", "city": "Angers"}]


def test_read_rows_of_an_empty_database(engine):
    rows = load_graph_links.read_rows(engine)

    assert all(value == [] for value in rows.values())


def test_report_lists_counts_and_skipped_rows():
    lines = load_graph_links.report(GraphLinks(skipped=["Facture f.jpg : article absent inconnu"]))

    assert "clients : 0" in lines
    assert "ecartes : 1" in lines
    assert lines[-1] == "  écarté — Facture f.jpg : article absent inconnu"


def test_main_without_neo4j_writes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(load_graph_links, "get_driver", lambda: None)

    assert load_graph_links.main(["--dry-run"]) == 1
    assert "rien n'est lu ni écrit" in capsys.readouterr().err


def test_main_stops_when_a_mapped_product_is_missing_from_the_catalogue(monkeypatch, engine, capsys):
    driver = FakeDriver([{"ref": "PVC-FEN-CONF-04"}])
    monkeypatch.setattr(load_graph_links, "get_driver", lambda: driver)
    monkeypatch.setattr(load_graph_links, "close_driver", lambda: None)
    monkeypatch.setattr(load_graph_links, "get_engine", lambda: engine)

    assert load_graph_links.main([]) == 1
    assert "Produits absents du catalogue" in capsys.readouterr().err
    # Only the catalogue read: no constraint, no write.
    assert len(driver.calls) == 1


def test_main_dry_run_reads_but_does_not_write(monkeypatch, engine):
    from app.domain.graph_links import ARTICLE_TO_PRODUCT

    driver = FakeDriver([{"ref": ref} for ref in ARTICLE_TO_PRODUCT.values()])
    monkeypatch.setattr(load_graph_links, "get_driver", lambda: driver)
    monkeypatch.setattr(load_graph_links, "close_driver", lambda: None)
    monkeypatch.setattr(load_graph_links, "get_engine", lambda: engine)

    assert load_graph_links.main(["--dry-run"]) == 0
    assert len(driver.calls) == 1

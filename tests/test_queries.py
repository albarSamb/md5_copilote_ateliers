"""Neo4jCatalogRepository with a driver double: checks parameters and result mapping."""

from datetime import date
from types import SimpleNamespace

from neo4j.time import Date

from app.graph.queries import GET_PRODUCT, SEARCH_PRODUCTS, Neo4jCatalogRepository


class FakeRecord:
    def __init__(self, data):
        self._data = data

    def data(self):
        return dict(self._data)


class FakeDriver:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def execute_query(self, query, params, database_):
        self.calls.append((query, params, database_))
        return SimpleNamespace(records=[FakeRecord(row) for row in self.rows])


def test_search_products_sends_normalized_words_and_uses_database():
    driver = FakeDriver([{"ref": "KL-FEN-ALU-01"}])

    result = Neo4jCatalogRepository(driver, "testdb").search_products("  Fenêtre ALU pour le salon ", 5)

    assert result == [{"ref": "KL-FEN-ALU-01"}]
    assert driver.calls == [
        (SEARCH_PRODUCTS, {"words": ["fenetre", "alu", "salon"], "limit": 5}, "testdb")
    ]


def test_search_products_empty_query_sends_no_words():
    driver = FakeDriver([])

    Neo4jCatalogRepository(driver, "testdb").search_products("   ", 5)

    assert driver.calls[0][1] == {"words": [], "limit": 5}


def test_get_product_returns_none_when_absent():
    driver = FakeDriver([])

    assert Neo4jCatalogRepository(driver, "testdb").get_product("INCONNU") is None
    assert driver.calls[0][0] == GET_PRODUCT


def test_list_agreements_converts_neo4j_dates():
    driver = FakeDriver(
        [{"supplier": "K-Line", "active": True, "discount_pct": 8.0, "end_date": Date(2026, 12, 31)}]
    )

    agreements = Neo4jCatalogRepository(driver, "testdb").list_agreements()

    assert agreements[0]["end_date"] == date(2026, 12, 31)
    assert type(agreements[0]["end_date"]) is date

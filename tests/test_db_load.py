from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool

from app.db_load import devis, devis_anomalies, devis_ecartes, devis_lignes, load_quotes, tarifs_perso
from app.ingest.quotes import QuoteWorkbook, read_quote_workbook
from tests.fake_workbooks import QUOTE_ROWS, TARIFF_ROWS, write_quote_workbook

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    yield engine
    engine.dispose()


@pytest.fixture
def workbook(tmp_path):
    return read_quote_workbook(write_quote_workbook(tmp_path / "suivi.xlsx", QUOTE_ROWS, TARIFF_ROWS))


def _count(engine, table):
    with engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(table)).scalar_one()


def test_load_quotes_writes_every_table(engine, workbook):
    counts = load_quotes(engine, workbook)

    assert counts == {
        "tarifs_perso": 1,
        "devis_ecartes": 1,
        "clients": 2,
        "devis": 2,
        "devis_lignes": 3,
        "devis_anomalies": 4,
    }
    with engine.connect() as connection:
        quote = connection.execute(select(devis).where(devis.c.numero == "D2026-002")).mappings().one()
        lines = connection.execute(
            select(devis_lignes.c.designation, devis_lignes.c.ref_tarif)
            .where(devis_lignes.c.numero == "D2026-002")
            .order_by(devis_lignes.c.position)
        ).all()
        dropped = connection.execute(select(devis_ecartes)).mappings().one()
        codes = connection.execute(
            select(devis_anomalies.c.code).where(devis_anomalies.c.numero == "D2026-002")
        ).scalars().all()
    assert quote["date_devis"] == date(2026, 3, 3)
    assert quote["date_source"] == "3/03"
    assert quote["montant_ht"] == Decimal("1300")
    assert quote["taux_tva"] is None
    assert quote["statut"] == "signe"
    assert quote["statut_source"] == "ok"
    assert quote["client_cle"] == "m leroy"
    assert quote["ligne_excel"] == 5
    assert lines == [("Fenêtre PVC 2 vantaux", "FEN-PVC-2V"), ("Store banne", None)]
    assert dropped["ligne_excel"] == 6 and dropped["type"] == "doublon"
    assert set(codes) == {"date_sans_annee", "tva_inconnue", "statut_interprete", "article_inconnu"}


def test_load_quotes_twice_gives_the_same_database(engine, workbook):
    first = load_quotes(engine, workbook)
    second = load_quotes(engine, workbook)

    assert first == second
    assert _count(engine, devis) == 2
    assert _count(engine, devis_lignes) == 3


def test_load_quotes_replaces_quotes_absent_from_the_new_workbook(engine, workbook, tmp_path):
    load_quotes(engine, workbook)
    smaller = read_quote_workbook(write_quote_workbook(tmp_path / "petit.xlsx", QUOTE_ROWS[:1], TARIFF_ROWS))

    load_quotes(engine, smaller)

    with engine.connect() as connection:
        assert connection.execute(select(devis.c.numero)).scalars().all() == ["D2026-001"]
    assert _count(engine, devis_ecartes) == 0


def test_load_quotes_with_an_empty_workbook_creates_empty_tables(engine, tmp_path):
    empty = read_quote_workbook(write_quote_workbook(tmp_path / "vide.xlsx", [], []))

    counts = load_quotes(engine, empty)

    assert set(counts.values()) == {0}
    assert _count(engine, devis) == 0


def test_a_failed_load_keeps_the_previous_data(engine, workbook):
    load_quotes(engine, workbook)
    broken = QuoteWorkbook(tariffs=workbook.tariffs * 2, cleaning=workbook.cleaning)

    with pytest.raises(IntegrityError):
        load_quotes(engine, broken)

    assert _count(engine, devis) == 2
    assert _count(engine, tarifs_perso) == 1

"""Planning workbook reading, SQL loading and load script (fictive workbooks, in-memory SQLite)."""

from datetime import date

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from app.db_load import load_planning, poses, poses_ecartees
from app.domain.quotes import tariff_from_row
from app.ingest.planning import read_planning
from scripts import load_planning as script
from tests.fake_workbooks import (
    PLANNING_ROWS,
    QUOTE_ROWS,
    TARIFF_HEADER,
    TARIFF_ROWS,
    write_planning_workbook,
    write_quote_workbook,
)

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

TARIFFS = tuple(tariff_from_row(dict(zip(TARIFF_HEADER, row))) for row in TARIFF_ROWS)


@pytest.fixture
def planning_path(tmp_path):
    return write_planning_workbook(tmp_path / "planning.xlsx", PLANNING_ROWS)


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    yield engine
    engine.dispose()


def _count(engine, table):
    with engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(table)).scalar_one()


def test_read_planning_cleans_rows_with_their_excel_row(planning_path):
    planning = read_planning(planning_path, TARIFFS)

    assert planning.rows_read == 3
    assert [(i.excel_row, i.install_date, i.tariff_ref) for i in planning.installs] == [
        (3, date(2026, 1, 7), "FEN-PVC-2V"),
        (4, date(2026, 1, 5), None),
    ]
    assert [r.excel_row for r in planning.rejected] == [6]


def test_read_planning_rejects_a_workbook_without_the_planning_sheet(tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "autre.xlsx"
    Workbook().save(path)

    with pytest.raises(ValueError):
        read_planning(path, TARIFFS)


def test_load_planning_writes_installs_and_rejected_rows(engine, planning_path):
    counts = load_planning(engine, read_planning(planning_path, TARIFFS))

    assert counts == {"poses_ecartees": 1, "poses": 2}
    with engine.connect() as connection:
        first = connection.execute(select(poses).where(poses.c.ligne_excel == 3)).mappings().one()
    assert first["date_pose"] == date(2026, 1, 7)
    assert first["equipe"] == "Kevin + Théo"
    assert first["client_cle"] == "mme durand"
    assert first["heures_reelles"] == 12


def test_load_planning_twice_gives_the_same_database(engine, planning_path):
    planning = read_planning(planning_path, TARIFFS)

    assert load_planning(engine, planning) == load_planning(engine, planning)
    assert _count(engine, poses) == 2
    assert _count(engine, poses_ecartees) == 1


def test_load_planning_with_an_empty_sheet(engine, tmp_path):
    empty = read_planning(write_planning_workbook(tmp_path / "vide.xlsx", []), TARIFFS)

    assert set(load_planning(engine, empty).values()) == {0}


def test_script_dry_run_prints_the_report_without_touching_the_database(planning_path, tmp_path, monkeypatch,
                                                                        capsys):
    quotes = write_quote_workbook(tmp_path / "suivi.xlsx", QUOTE_ROWS, TARIFF_ROWS)
    monkeypatch.setattr(script, "get_engine", lambda: pytest.fail("dry run must not open the database"))

    assert script.main(["--dry-run", "--path", str(planning_path), "--quotes", str(quotes)]) == 0

    output = capsys.readouterr().out
    assert "Lignes lues : 3" in output
    assert "Poses retenues : 2" in output
    assert "rejetée ligne 6" in output
    assert "Heures réelles absentes : 1" in output
    assert "Ouvrages hors tarifs perso : 1" in output


def test_script_writes_into_the_configured_database(planning_path, tmp_path, monkeypatch, capsys, engine):
    quotes = write_quote_workbook(tmp_path / "suivi.xlsx", QUOTE_ROWS, TARIFF_ROWS)
    monkeypatch.setattr(script, "get_engine", lambda: engine)

    assert script.main(["--path", str(planning_path), "--quotes", str(quotes)]) == 0

    assert "'poses': 2" in capsys.readouterr().out


def test_script_without_database_url_fails(planning_path, tmp_path, monkeypatch, capsys):
    quotes = write_quote_workbook(tmp_path / "suivi.xlsx", QUOTE_ROWS, TARIFF_ROWS)
    monkeypatch.setattr(script, "get_engine", lambda: None)

    assert script.main(["--path", str(planning_path), "--quotes", str(quotes)]) == 1
    assert "DATABASE_URL absent" in capsys.readouterr().err

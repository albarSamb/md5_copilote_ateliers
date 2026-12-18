import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from scripts import load_quotes as script
from tests.fake_workbooks import QUOTE_ROWS, TARIFF_ROWS, write_quote_workbook

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")


@pytest.fixture
def path(tmp_path):
    return write_quote_workbook(tmp_path / "suivi.xlsx", QUOTE_ROWS, TARIFF_ROWS)


def test_dry_run_prints_the_report_and_never_touches_the_database(path, monkeypatch, capsys):
    monkeypatch.setattr(script, "get_engine", lambda: pytest.fail("dry run must not open the database"))

    assert script.main(["--dry-run", "--path", str(path)]) == 0

    output = capsys.readouterr().out
    assert "Lignes lues : 3" in output
    assert "Devis retenus : 2" in output
    assert "Doublons écartés : 1" in output
    assert "écartée ligne 6 (D2026-002)" in output
    assert "tva_inconnue : 1" in output


def test_load_writes_into_the_configured_database(path, monkeypatch, capsys):
    engine = create_engine("sqlite://", poolclass=StaticPool)
    monkeypatch.setattr(script, "get_engine", lambda: engine)

    assert script.main(["--path", str(path)]) == 0

    assert "'devis': 2" in capsys.readouterr().out
    engine.dispose()


def test_load_without_database_url_fails(path, monkeypatch, capsys):
    monkeypatch.setattr(script, "get_engine", lambda: None)

    assert script.main(["--path", str(path)]) == 1
    assert "DATABASE_URL absent" in capsys.readouterr().err


def test_missing_workbook_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        script.main(["--dry-run", "--path", str(tmp_path / "absent.xlsx")])

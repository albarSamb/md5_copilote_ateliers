import pytest

from app.db import normalize_database_url


def test_render_postgres_url_uses_psycopg3_driver():
    url = "postgresql://user:secret@host.frankfurt-postgres.render.com/db"

    assert normalize_database_url(url) == "postgresql+psycopg://user:secret@host.frankfurt-postgres.render.com/db"


def test_legacy_postgres_scheme_is_normalized():
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"


def test_sqlite_url_is_kept_unchanged():
    assert normalize_database_url("sqlite:///local.db") == "sqlite:///local.db"


@pytest.mark.parametrize("url", ["", "   "])
def test_empty_url_is_rejected(url):
    with pytest.raises(ValueError):
        normalize_database_url(url)

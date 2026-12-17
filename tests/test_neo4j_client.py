import ssl

import pytest

from app.graph.neo4j_client import resolve_driver_target


def test_aura_uri_gets_explicit_certifi_tls_context():
    # Regression: on some Windows machines the system store lacks the root CA
    # used by Aura, so "neo4j+s://" fails with CERTIFICATE_VERIFY_FAILED.
    uri, ssl_context = resolve_driver_target("neo4j+s://abcd1234.databases.neo4j.io")

    assert uri == "neo4j://abcd1234.databases.neo4j.io"
    assert isinstance(ssl_context, ssl.SSLContext)
    assert ssl_context.verify_mode == ssl.CERT_REQUIRED
    assert ssl_context.check_hostname is True


def test_bolt_secure_uri_is_handled_the_same_way():
    uri, ssl_context = resolve_driver_target("bolt+s://host:7687")

    assert uri == "bolt://host:7687"
    assert isinstance(ssl_context, ssl.SSLContext)


def test_plain_local_uri_is_kept_without_tls():
    assert resolve_driver_target("neo4j://localhost:7687") == ("neo4j://localhost:7687", None)


@pytest.mark.parametrize("uri", ["", "   "])
def test_empty_uri_is_rejected(uri):
    with pytest.raises(ValueError):
        resolve_driver_target(uri)

"""Neo4j Aura access."""

import logging
import ssl

import certifi
from neo4j import Driver, GraphDatabase

from app.config import get_settings

logger = logging.getLogger(__name__)

CONNECTION_TIMEOUT_SECONDS = 5.0
HEARTBEAT_ID = "keepalive"
_SECURE_SCHEMES = {"neo4j+s://": "neo4j://", "bolt+s://": "bolt://"}

_driver: Driver | None = None


def resolve_driver_target(uri: str) -> tuple[str, ssl.SSLContext | None]:
    """Return the URI for the driver and, for encrypted schemes, an explicit TLS context.

    The "+s" schemes rely on the operating system trust store, which may lack the
    root CA used by Aura (seen on Windows). Using certifi's bundle makes certificate
    verification identical on every machine, without disabling it.
    """
    uri = uri.strip()
    if not uri:
        raise ValueError("NEO4J_URI is empty")
    for secure_prefix, plain_prefix in _SECURE_SCHEMES.items():
        if uri.startswith(secure_prefix):
            return plain_prefix + uri[len(secure_prefix):], ssl.create_default_context(cafile=certifi.where())
    return uri, None


def get_driver() -> Driver | None:
    """Return the shared driver, or None when Neo4j is not configured."""
    global _driver
    if _driver is None:
        settings = get_settings()
        if not (settings.neo4j_uri and settings.neo4j_username and settings.neo4j_password):
            return None
        uri, ssl_context = resolve_driver_target(settings.neo4j_uri)
        tls_options = {"ssl_context": ssl_context} if ssl_context else {}
        _driver = GraphDatabase.driver(
            uri,
            auth=(settings.neo4j_username, settings.neo4j_password),
            connection_timeout=CONNECTION_TIMEOUT_SECONDS,
            **tls_options,
        )
    return _driver


def close_driver() -> None:
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None


def check_neo4j() -> bool:
    driver = get_driver()
    if driver is None:
        return False
    try:
        driver.verify_connectivity()
        return True
    except Exception:
        logger.exception("Neo4j check failed")
        return False


def write_heartbeat() -> str:
    """Write a heartbeat node and return its ISO timestamp.

    Aura Free pauses an instance after 72 hours without any write query,
    so a daily scheduled call keeps it running.
    """
    driver = get_driver()
    if driver is None:
        raise RuntimeError("Neo4j is not configured")
    records, _, _ = driver.execute_query(
        "MERGE (h:Heartbeat {id: $id}) SET h.at = datetime() RETURN toString(h.at) AS at",
        id=HEARTBEAT_ID,
        database_=get_settings().neo4j_database,
    )
    return records[0]["at"]

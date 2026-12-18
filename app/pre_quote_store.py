"""Pre-quotes written by the app itself (step 11): a draft, corrected by Bruno, then validated (frozen)."""

import json
from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Integer, Numeric, String, Table, Text, insert, select, update
from sqlalchemy.engine import Engine

from app.db_load import metadata

DRAFT = "brouillon"
VALIDATED = "valide"

pre_devis = Table(
    "pre_devis",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cree_le", DateTime(timezone=True), nullable=False),
    Column("statut", String(10), nullable=False),
    Column("client", String(200)),
    Column("note", Text, nullable=False),
    Column("saisie", Text, nullable=False),     # JSON: context, lines, questions (what pricing starts from)
    Column("chiffrage", Text, nullable=False),  # JSON: last computed pricing
    Column("total_ht", Numeric(12, 2)),
    Column("total_ttc", Numeric(12, 2)),
    Column("modele", String(100)),
    Column("duree_ms", Integer),
    Column("valide_le", DateTime(timezone=True)),
)


def _now() -> datetime:
    return datetime.now(UTC)


def _row(row) -> dict:
    return {
        "id": row.id, "created_at": row.cree_le, "status": row.statut, "client": row.client, "note": row.note,
        "input": json.loads(row.saisie), "pricing": json.loads(row.chiffrage), "model": row.modele,
        "duration_ms": row.duree_ms, "validated_at": row.valide_le,
    }


class SqlPreQuoteStore:
    def __init__(self, engine: Engine):
        self._engine = engine
        pre_devis.create(engine, checkfirst=True)

    def create(self, *, client, note, saisie: dict, chiffrage: dict, totals, model, duration_ms) -> int:
        with self._engine.begin() as connection:
            result = connection.execute(insert(pre_devis).values(
                cree_le=_now(), statut=DRAFT, client=client, note=note, saisie=json.dumps(saisie),
                chiffrage=json.dumps(chiffrage), total_ht=totals[0], total_ttc=totals[1], modele=model,
                duree_ms=duration_ms))
            return result.inserted_primary_key[0]

    def get(self, quote_id: int) -> dict | None:
        with self._engine.connect() as connection:
            row = connection.execute(select(pre_devis).where(pre_devis.c.id == quote_id)).first()
        return _row(row) if row else None

    def list(self, limit: int = 50) -> list[dict]:
        query = select(pre_devis).order_by(pre_devis.c.id.desc()).limit(limit)
        with self._engine.connect() as connection:
            return [_row(row) for row in connection.execute(query)]

    def update_draft(self, quote_id: int, *, client, saisie: dict, chiffrage: dict, totals) -> bool:
        """Replace a draft's input and pricing; False if it is not a draft any more."""
        with self._engine.begin() as connection:
            result = connection.execute(
                update(pre_devis).where(pre_devis.c.id == quote_id, pre_devis.c.statut == DRAFT)
                .values(client=client, saisie=json.dumps(saisie), chiffrage=json.dumps(chiffrage),
                        total_ht=totals[0], total_ttc=totals[1]))
            return result.rowcount == 1

    def validate(self, quote_id: int) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(pre_devis).where(pre_devis.c.id == quote_id, pre_devis.c.statut == DRAFT)
                .values(statut=VALIDATED, valide_le=_now()))
            return result.rowcount == 1

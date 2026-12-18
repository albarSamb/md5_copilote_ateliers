"""Accounting queries: reconciliation by client with the signed quotes, and the list of inconsistent entries.

Definitions: docs/etapes/06-compta-planning.md. Entries with an anomaly never enter a sum.
"""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.engine import Engine

from app.db_load import clients, devis, ecriture_anomalies, ecritures, ecritures_rejetees
from app.domain.accounting import BANK, SALES

SIGNED = "signe"
CLIENT_TRANSFER_PREFIX = "VIR CLIENT"
CENT = Decimal("0.01")

_clean = ~exists().where(ecriture_anomalies.c.ligne == ecritures.c.ligne)


def _money(value) -> float:
    return float(Decimal(value or 0).quantize(CENT))


def _optional(value) -> float | None:
    return None if value is None else float(value)


class SqlAccountingRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def reconciliation(self) -> dict:
        with self._engine.connect() as connection:
            signed = dict(connection.execute(
                select(devis.c.client_cle, func.sum(devis.c.montant_ht))
                .where(devis.c.statut == SIGNED)
                .group_by(devis.c.client_cle)
            ).all())
            names = dict(connection.execute(select(clients.c.cle, clients.c.nom)).all())
            invoiced = {
                key: (name, amount, count)
                for key, name, amount, count in connection.execute(
                    select(ecritures.c.client_cle, func.min(ecritures.c.client_nom), func.sum(ecritures.c.credit),
                           func.count())
                    .where(ecritures.c.journal == SALES, ecritures.c.credit.is_not(None), _clean)
                    .group_by(ecritures.c.client_cle)
                )
            }
            collected, collected_count = connection.execute(
                select(func.sum(ecritures.c.debit), func.count())
                .where(
                    ecritures.c.journal == BANK,
                    func.upper(ecritures.c.libelle).like(f"{CLIENT_TRANSFER_PREFIX}%"),
                    ecritures.c.debit.is_not(None),
                    _clean,
                )
            ).one()

        rows = []
        for key in set(signed) | set(invoiced):
            signed_amount = Decimal(signed.get(key) or 0)
            invoice_name, invoiced_amount, invoice_count = invoiced.get(key, (None, Decimal(0), 0))
            invoiced_amount = Decimal(invoiced_amount or 0)
            if not signed_amount and not invoiced_amount:
                continue
            rows.append({
                "client": names.get(key) or invoice_name or key,
                "signed_ht": _money(signed_amount),
                "invoiced": _money(invoiced_amount),
                "invoices": invoice_count,
                "gap": _money(invoiced_amount - signed_amount),
            })
        rows.sort(key=lambda row: row["client"].lower())
        return {
            "signed_ht": _money(sum((Decimal(v or 0) for v in signed.values()), Decimal(0))),
            "invoiced": _money(sum((Decimal(v[1] or 0) for v in invoiced.values()), Decimal(0))),
            "invoices": sum(v[2] for v in invoiced.values()),
            "collected": _money(collected),
            "collected_entries": collected_count,
            "clients": rows,
        }

    def quality(self) -> dict:
        with self._engine.connect() as connection:
            total = connection.execute(select(func.count()).select_from(ecritures)).scalar_one()
            flagged = connection.execute(
                select(ecriture_anomalies.c.code, ecritures)
                .join(ecritures, ecritures.c.ligne == ecriture_anomalies.c.ligne)
                .order_by(ecriture_anomalies.c.code, ecritures.c.ligne)
            ).mappings().all()
            rejected = connection.execute(
                select(ecritures_rejetees).order_by(ecritures_rejetees.c.ligne)
            ).mappings().all()
        by_code: dict[str, list[dict]] = defaultdict(list)
        for row in flagged:
            by_code[row["code"]].append({
                "line": row["ligne"],
                "journal": row["journal"],
                "piece_ref": row["piece"],
                "label": row["libelle"],
                "debit": _optional(row["debit"]),
                "credit": _optional(row["credit"]),
            })
        return {
            "entries": total,
            "entries_with_anomaly": len({row["ligne"] for row in flagged}),
            "anomalies": [{"code": code, "count": len(items), "entries": items} for code, items in by_code.items()],
            "rejected": [{"line": row["ligne"], "reason": row["motif"]} for row in rejected],
        }

"""Read-only SQL queries on the cleaned quotes (tables defined in app.db_load)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.db_load import clients, devis, devis_anomalies, devis_ecartes, devis_lignes
from app.domain.text import normalize

NO_STATUS = "absent"


@dataclass(frozen=True)
class QuoteFilters:
    status: str | None = None
    client: str | None = None
    date_from: date | None = None
    date_to: date | None = None


def _conditions(filters: QuoteFilters) -> list:
    conditions = []
    if filters.status == NO_STATUS:
        conditions.append(devis.c.statut.is_(None))
    elif filters.status is not None:
        conditions.append(devis.c.statut == filters.status)
    client_key = normalize(filters.client)
    if client_key:
        conditions.append(devis.c.client_cle.contains(client_key, autoescape=True))
    if filters.date_from is not None:
        conditions.append(devis.c.date_devis >= filters.date_from)
    if filters.date_to is not None:
        conditions.append(devis.c.date_devis <= filters.date_to)
    return conditions


def _float(value) -> float | None:
    return None if value is None else float(value)


class SqlQuoteRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def list_quotes(self, filters: QuoteFilters, limit: int, offset: int) -> tuple[int, list[dict]]:
        conditions = _conditions(filters)
        with self._engine.connect() as connection:
            total = connection.execute(
                select(func.count()).select_from(devis).where(*conditions)
            ).scalar_one()
            rows = connection.execute(
                select(devis, clients.c.nom, clients.c.type)
                .join(clients, clients.c.cle == devis.c.client_cle)
                .where(*conditions)
                .order_by(devis.c.numero)
                .limit(limit)
                .offset(offset)
            ).mappings().all()
            numbers = [row["numero"] for row in rows]
            lines = defaultdict(list)
            anomalies = defaultdict(list)
            if numbers:
                for line in connection.execute(
                    select(devis_lignes)
                    .where(devis_lignes.c.numero.in_(numbers))
                    .order_by(devis_lignes.c.numero, devis_lignes.c.position)
                ).mappings():
                    lines[line["numero"]].append(
                        {"position": line["position"], "designation": line["designation"],
                         "tariff_ref": line["ref_tarif"]}
                    )
                for anomaly in connection.execute(
                    select(devis_anomalies)
                    .where(devis_anomalies.c.numero.in_(numbers))
                    .order_by(devis_anomalies.c.numero, devis_anomalies.c.code)
                ).mappings():
                    anomalies[anomaly["numero"]].append(anomaly["code"])
        return total, [
            {
                "number": row["numero"],
                "number_source": row["numero_source"],
                "date": row["date_devis"],
                "date_source": row["date_source"],
                "client": row["nom"],
                "client_kind": row["type"],
                "city": row["ville"],
                "amount_ht": _float(row["montant_ht"]),
                "amount_source": row["montant_source"],
                "vat_rate": _float(row["taux_tva"]),
                "vat_source": row["tva_source"],
                "rge_mentioned": row["rge_mentionne"],
                "status": row["statut"],
                "status_source": row["statut_source"],
                "reminders": row["relances"],
                "remark": row["remarque"],
                "excel_row": row["ligne_excel"],
                "lines": lines[row["numero"]],
                "anomalies": anomalies[row["numero"]],
            }
            for row in rows
        ]

    def quality_report(self) -> dict:
        with self._engine.connect() as connection:
            total = connection.execute(select(func.count()).select_from(devis)).scalar_one()
            with_anomaly = connection.execute(
                select(func.count(func.distinct(devis_anomalies.c.numero)))
            ).scalar_one()
            by_code = defaultdict(list)
            for code, number in connection.execute(
                select(devis_anomalies.c.code, devis_anomalies.c.numero)
                .order_by(devis_anomalies.c.code, devis_anomalies.c.numero)
            ):
                by_code[code].append(number)
            excluded = connection.execute(
                select(devis_ecartes).order_by(devis_ecartes.c.ligne_excel)
            ).mappings().all()
        return {
            "quotes": total,
            "quotes_without_anomaly": total - with_anomaly,
            "anomalies": [
                {"code": code, "count": len(numbers), "quotes": numbers} for code, numbers in by_code.items()
            ],
            "excluded_rows": [
                {"excel_row": row["ligne_excel"], "number": row["numero"], "kind": row["type"],
                 "reason": row["motif"]}
                for row in excluded
            ],
        }

"""Dashboard aggregates on the cleaned quotes and the installation planning.

Indicator definitions: docs/etapes/05-tableau-de-bord.md.
"""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.engine import Engine

from app.db_load import TEAM_SEPARATOR, devis, devis_anomalies, poses

SIGNED = "signe"
LOST = "perdu"
OPEN_STATUSES = ("envoye", "relance", "en_attente", "a_refaire")
SUSPECTED_DUPLICATE = "doublon_suspect"
RATE_DECIMALS = 4


def _amount(value) -> float:
    return float(value or 0)


def _hours(value) -> float | None:
    return None if value is None else float(value)


def _rate(signed: int, base: int) -> dict:
    rate = round(signed / base, RATE_DECIMALS) if base else None
    return {"rate": rate, "signed": signed, "base": base}


class SqlDashboardRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def kpis(self) -> dict:
        with self._engine.connect() as connection:
            by_status = {
                status: (count, amount or Decimal(0))
                for status, count, amount in connection.execute(
                    select(devis.c.statut, func.count(), func.sum(devis.c.montant_ht)).group_by(devis.c.statut)
                )
            }
            without_amount = connection.execute(
                select(func.count()).select_from(devis).where(devis.c.montant_ht.is_(None))
            ).scalar_one()
            suspected = connection.execute(
                select(func.count(func.distinct(devis_anomalies.c.numero)))
                .where(devis_anomalies.c.code == SUSPECTED_DUPLICATE)
            ).scalar_one()

        def group(*statuses) -> dict:
            count = sum(by_status.get(s, (0, 0))[0] for s in statuses)
            amount = sum((by_status.get(s, (0, Decimal(0)))[1] for s in statuses), Decimal(0))
            return {"count": count, "amount_ht": _amount(amount)}

        total = sum(count for count, _ in by_status.values())
        signed = group(SIGNED)
        lost = group(LOST)
        to_qualify = group(None)
        return {
            "quotes": total,
            "signed": signed,
            "lost": lost,
            "open": group(*OPEN_STATUSES),
            "to_qualify": to_qualify,
            "signature_rate_decided": _rate(signed["count"], signed["count"] + lost["count"]),
            "signature_rate_with_status": _rate(signed["count"], total - to_qualify["count"]),
            "suspected_duplicates": suspected,
            "quotes_without_amount": without_amount,
        }

    def monthly(self, year: int) -> dict:
        month = func.extract("month", devis.c.date_devis)
        is_signed = devis.c.statut == SIGNED
        with self._engine.connect() as connection:
            rows = {
                int(m): (quotes, signed or 0, amount)
                for m, quotes, signed, amount in connection.execute(
                    select(
                        month,
                        func.count(),
                        func.sum(case((is_signed, 1), else_=0)),
                        func.sum(case((is_signed, devis.c.montant_ht), else_=None)),
                    )
                    .where(devis.c.date_devis.between(date(year, 1, 1), date(year, 12, 31)))
                    .group_by(month)
                )
            }
            without_date = connection.execute(
                select(func.count()).select_from(devis).where(devis.c.date_devis.is_(None))
            ).scalar_one()
        months = []
        for number in range(1, 13):
            quotes, signed, amount = rows.get(number, (0, 0, None))
            months.append(
                {"month": number, "label": f"{year}-{number:02d}", "quotes": quotes, "signed": int(signed),
                 "signed_amount_ht": _amount(amount)}
            )
        return {"year": year, "months": months, "quotes_without_date": without_date}

    def install_hours(self) -> dict:
        """Planned vs actual hours; the comparison only uses installs whose actual hours are known."""
        with self._engine.connect() as connection:
            rows = connection.execute(select(poses.c.heures_prevues, poses.c.heures_reelles)).all()
        planned = [Decimal(p) for p, _ in rows]
        done = [(Decimal(p), Decimal(a)) for p, a in rows if a is not None]
        overruns = [a - p for p, a in done if a > p]
        planned_done = sum((p for p, _ in done), Decimal(0))
        actual = sum((a for _, a in done), Decimal(0))
        return {
            "installs": len(rows),
            "planned_hours": float(sum(planned, Decimal(0))),
            "with_actual": len(done),
            "missing_actual": len(rows) - len(done),
            "planned_hours_with_actual": float(planned_done),
            "actual_hours": float(actual),
            "gap_hours": float(actual - planned_done),
            "overruns": len(overruns),
            "overrun_hours": float(sum(overruns, Decimal(0))),
        }

    def week_installs(self, year: int, week: int) -> dict:
        try:
            start = date.fromisocalendar(year, week, 1)
        except ValueError as exc:
            raise ValueError(f"Semaine {week} impossible en {year}") from exc
        end = start + timedelta(days=6)
        with self._engine.connect() as connection:
            rows = connection.execute(
                select(poses)
                .where(poses.c.date_pose.between(start, end))
                .order_by(poses.c.date_pose, poses.c.ligne_excel)
            ).mappings().all()
        installs = [
            {
                "date": row["date_pose"],
                "day_source": row["jour_source"],
                "team": row["equipe"].split(TEAM_SEPARATOR),
                "client": row["client_nom"],
                "city": row["ville"],
                "work": row["ouvrage"],
                "tariff_ref": row["ref_tarif"],
                "planned_hours": _hours(row["heures_prevues"]),
                "actual_hours": _hours(row["heures_reelles"]),
                "note": row["note"],
                "excel_row": row["ligne_excel"],
            }
            for row in rows
        ]
        return {
            "year": year,
            "week": week,
            "start": start,
            "end": end,
            "installs": installs,
            "planned_hours": float(sum(Decimal(str(i["planned_hours"])) for i in installs)),
        }

"""Read the cleaned quotes and installs needed by the alert rules (step 7)."""

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.db_load import clients, devis, poses
from app.domain.alerts import InstallFacts, QuoteFacts


class SqlAlertRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def quotes(self) -> list[QuoteFacts]:
        query = select(
            devis.c.numero, devis.c.date_devis, clients.c.nom, devis.c.montant_ht, devis.c.statut,
            devis.c.relances, devis.c.taux_tva, devis.c.rge_mentionne,
        ).join(clients, clients.c.cle == devis.c.client_cle)
        with self._engine.connect() as connection:
            rows = connection.execute(query).all()
        return [
            QuoteFacts(number=row.numero, date=row.date_devis, client=row.nom, amount_ht=row.montant_ht,
                       status=row.statut, reminders=row.relances, vat_rate=row.taux_tva,
                       rge_mentioned=row.rge_mentionne)
            for row in rows
        ]

    def installs(self) -> list[InstallFacts]:
        query = select(
            poses.c.ligne_excel, poses.c.date_pose, poses.c.client_nom, poses.c.ouvrage,
            poses.c.heures_prevues, poses.c.heures_reelles,
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).all()
        return [
            InstallFacts(excel_row=row.ligne_excel, date=row.date_pose, client=row.client_nom, work=row.ouvrage,
                         planned_hours=row.heures_prevues, actual_hours=row.heures_reelles)
            for row in rows
        ]

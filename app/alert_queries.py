"""Read the cleaned quotes, installs, invoice and old quote anomalies needed by the alert rules (steps 7, 9, 10)."""

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.db_load import (
    clients,
    devis,
    devis_ancien_anomalies,
    devis_anciens,
    facture_anomalies,
    factures_fournisseurs,
    poses,
)
from app.domain.alerts import InstallFacts, InvoicePriceFacts, OldQuoteVatFacts, QuoteFacts
from app.domain.invoices import PRICE_ABOVE_TARIFF
from app.domain.old_quotes import REDUCED_FOR_NON_PRIVATE, REDUCED_WITHOUT_CERTIFICATE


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

    def invoice_price_anomalies(self) -> list[InvoicePriceFacts]:
        f = factures_fournisseurs
        query = (
            select(f.c.fichier, f.c.numero, f.c.fournisseur, f.c.date_facture, facture_anomalies.c.detail)
            .join(facture_anomalies, facture_anomalies.c.fichier == f.c.fichier)
            .where(facture_anomalies.c.code == PRICE_ABOVE_TARIFF)
            .order_by(f.c.date_facture, f.c.fichier, facture_anomalies.c.rang)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).all()
        return [InvoicePriceFacts(file_id=row.fichier, number=row.numero, supplier=row.fournisseur,
                                  date=row.date_facture, detail=row.detail) for row in rows]

    def old_quote_vat_anomalies(self) -> list[OldQuoteVatFacts]:
        d, a = devis_anciens, devis_ancien_anomalies
        query = (
            select(a.c.code, d.c.fichier, d.c.numero, d.c.client, a.c.detail)
            .join(d, d.c.fichier == a.c.fichier)
            .where(a.c.code.in_((REDUCED_WITHOUT_CERTIFICATE, REDUCED_FOR_NON_PRIVATE)))
            .order_by(d.c.fichier, a.c.rang)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).all()
        return [OldQuoteVatFacts(rule=row.code, file_name=row.fichier, number=row.numero, client=row.client,
                                 detail=row.detail) for row in rows]

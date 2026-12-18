"""Read the old PDF quotes loaded by scripts/load_old_quotes.py (step 10)."""

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.db_load import devis_ancien_anomalies, devis_ancien_lignes, devis_anciens


def _float(value):
    return None if value is None else float(value)


class SqlOldQuoteRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def old_quotes(self) -> list[dict]:
        """Every old quote in file order, with its lines and anomalies."""
        d = devis_anciens
        with self._engine.connect() as connection:
            heads = connection.execute(select(d).order_by(d.c.fichier)).all()
            lines = connection.execute(select(devis_ancien_lignes).order_by(
                devis_ancien_lignes.c.fichier, devis_ancien_lignes.c.position)).all()
            anomalies = connection.execute(select(devis_ancien_anomalies).order_by(
                devis_ancien_anomalies.c.fichier, devis_ancien_anomalies.c.rang)).all()
        return [
            {
                "file_name": head.fichier, "number": head.numero, "canonical_number": head.numero_canonique,
                "client": head.client, "city": head.ville, "total_ht": _float(head.total_ht),
                "vat_rate": _float(head.taux_tva), "vat": _float(head.tva), "total_ttc": _float(head.total_ttc),
                "computed_total_ht": _float(head.total_ht_calcule), "install_label": head.pose_libelle,
                "install_amount": _float(head.pose_montant), "certificate_missing": head.attestation_manquante,
                "lines": [
                    {"position": line.position, "quantity": _float(line.quantite), "label": line.designation,
                     "amount_ht": _float(line.montant_ht)}
                    for line in lines if line.fichier == head.fichier
                ],
                "anomalies": [{"code": a.code, "detail": a.detail} for a in anomalies if a.fichier == head.fichier],
            }
            for head in heads
        ]

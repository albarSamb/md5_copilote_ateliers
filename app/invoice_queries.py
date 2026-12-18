"""Read the supplier invoices loaded by scripts/load_invoices.py (step 9)."""

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.db_load import NOTES_SEPARATOR, facture_anomalies, facture_comparaison, facture_lignes, factures_fournisseurs


def _float(value):
    return None if value is None else float(value)


class SqlInvoiceRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def invoices(self) -> list[dict]:
        """Every invoice, oldest first, with its lines and anomalies."""
        f = factures_fournisseurs
        with self._engine.connect() as connection:
            heads = connection.execute(select(f).order_by(f.c.date_facture, f.c.fichier)).all()
            lines = connection.execute(
                select(facture_lignes).order_by(facture_lignes.c.fichier, facture_lignes.c.position)).all()
            anomalies = connection.execute(
                select(facture_anomalies).order_by(facture_anomalies.c.fichier, facture_anomalies.c.rang)).all()
        result = []
        for head in heads:
            result.append({
                "file_id": head.fichier, "reader": head.lecteur, "supplier": head.fournisseur,
                "number": head.numero, "date": head.date_facture, "total_ht": _float(head.total_ht),
                "vat_rate": _float(head.taux_tva), "vat": _float(head.tva), "total_ttc": _float(head.total_ttc),
                "computed_total_ht": _float(head.total_ht_calcule),
                "notes": head.mentions.split(NOTES_SEPARATOR) if head.mentions else [],
                "lines": [
                    {"position": line.position, "ref": line.ref, "designation": line.designation,
                     "quantity": _float(line.quantite), "unit_price_ht": _float(line.prix_unitaire_ht),
                     "line_total": _float(line.total_ligne), "tariff_ref": line.ref_tarif,
                     "tariff_price": _float(line.prix_tarif), "gap_pct": _float(line.ecart_pct)}
                    for line in lines if line.fichier == head.fichier
                ],
                "anomalies": [{"code": a.code, "detail": a.detail} for a in anomalies if a.fichier == head.fichier],
            })
        return result

    def comparison(self) -> list[dict]:
        """Fields read right per reader, overall and by family, in the stored order."""
        c = facture_comparaison
        with self._engine.connect() as connection:
            rows = connection.execute(select(c).order_by(c.c.lecteur.desc(), c.c.rang)).all()
        readers: dict[str, dict] = {}
        for row in rows:
            reader = readers.setdefault(row.lecteur, {"reader": row.lecteur, "correct": 0, "fields": 0,
                                                      "mean_seconds": _float(row.secondes_moy), "families": []})
            reader["correct"] += row.justes
            reader["fields"] += row.total
            reader["families"].append({"family": row.famille, "correct": row.justes, "fields": row.total})
        return list(readers.values())

"""SQL schema for the cleaned quotes, and their loading.

The tables mirror the workbook: each load replaces their whole content in one transaction,
so running it twice gives the same database and a failed load leaves the previous one intact.
"""

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    delete,
    insert,
)
from sqlalchemy.engine import Engine

from app.ingest.quotes import QuoteWorkbook

metadata = MetaData()

clients = Table(
    "clients",
    metadata,
    Column("cle", String(200), primary_key=True),
    Column("nom", String(200), nullable=False),
    Column("type", String(30), nullable=False),
)

devis = Table(
    "devis",
    metadata,
    Column("numero", String(20), primary_key=True),
    Column("numero_source", String(50), nullable=False),
    Column("date_devis", Date),
    Column("date_source", String(50)),
    Column("client_cle", String(200), ForeignKey("clients.cle"), nullable=False),
    Column("ville", String(100)),
    Column("montant_ht", Numeric(12, 2)),
    Column("montant_source", String(50)),
    Column("taux_tva", Numeric(4, 1)),
    Column("tva_source", String(50)),
    Column("rge_mentionne", Boolean, nullable=False),
    Column("statut", String(30)),
    Column("statut_source", String(100)),
    Column("relances", Integer, nullable=False),
    Column("remarque", Text),
    Column("ligne_excel", Integer, nullable=False),
)

devis_lignes = Table(
    "devis_lignes",
    metadata,
    Column("numero", String(20), ForeignKey("devis.numero"), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("designation", String(200), nullable=False),
    Column("ref_tarif", String(50)),
)

devis_anomalies = Table(
    "devis_anomalies",
    metadata,
    Column("numero", String(20), ForeignKey("devis.numero"), primary_key=True),
    Column("code", String(30), primary_key=True),
)

# Rows of the sheet that did not become a quote: marked duplicates and unreadable rows.
devis_ecartes = Table(
    "devis_ecartes",
    metadata,
    Column("ligne_excel", Integer, primary_key=True),
    Column("numero", String(50), nullable=False),
    Column("type", String(10), nullable=False),
    Column("motif", Text, nullable=False),
)

tarifs_perso = Table(
    "tarifs_perso",
    metadata,
    Column("ref", String(50), primary_key=True),
    Column("designation", String(200)),
    Column("prix_achat_ht", Numeric(12, 2)),
    Column("prix_vente", Numeric(12, 2)),
    Column("prix_vente_approx", Boolean, nullable=False),
    Column("fournisseur", String(100)),
    Column("fournisseur_source", String(100)),
    Column("maj_source", String(50)),
)

# Children first, so deleting never breaks a foreign key.
_DELETE_ORDER = (devis_anomalies, devis_lignes, devis, clients, devis_ecartes, tarifs_perso)


def create_schema(engine: Engine) -> None:
    metadata.create_all(engine, checkfirst=True)


def _rows(workbook: QuoteWorkbook) -> dict[Table, list[dict]]:
    quotes = workbook.cleaning.quotes
    client_rows: dict[str, dict] = {}
    for quote in quotes:
        # First spelling met wins: the key is what identifies the client.
        client_rows.setdefault(
            quote.client.key, {"cle": quote.client.key, "nom": quote.client.name, "type": quote.client.kind}
        )
    return {
        clients: list(client_rows.values()),
        devis: [
            {
                "numero": q.number,
                "numero_source": q.number_source,
                "date_devis": q.quote_date,
                "date_source": q.date_source,
                "client_cle": q.client.key,
                "ville": q.city,
                "montant_ht": q.amount_ht,
                "montant_source": q.amount_source,
                "taux_tva": q.vat_rate,
                "tva_source": q.vat_source,
                "rge_mentionne": q.rge_mentioned,
                "statut": q.status,
                "statut_source": q.status_source,
                "relances": q.reminders,
                "remarque": q.remark,
                "ligne_excel": q.excel_row,
            }
            for q in quotes
        ],
        devis_lignes: [
            {"numero": q.number, "position": line.position, "designation": line.designation,
             "ref_tarif": line.tariff_ref}
            for q in quotes
            for line in q.lines
        ],
        devis_anomalies: [{"numero": q.number, "code": code} for q in quotes for code in q.anomalies],
        devis_ecartes: [
            *({"ligne_excel": d.excel_row, "numero": d.number, "type": "doublon", "motif": d.reason}
              for d in workbook.cleaning.dropped),
            *({"ligne_excel": r.excel_row, "numero": r.number_source, "type": "rejet", "motif": r.reason}
              for r in workbook.cleaning.rejected),
        ],
        tarifs_perso: [
            {
                "ref": t.ref,
                "designation": t.designation,
                "prix_achat_ht": t.purchase_price_ht,
                "prix_vente": t.sale_price,
                "prix_vente_approx": t.sale_price_approx,
                "fournisseur": t.supplier,
                "fournisseur_source": t.supplier_source,
                "maj_source": t.update_source,
            }
            for t in workbook.tariffs
        ],
    }


def load_quotes(engine: Engine, workbook: QuoteWorkbook) -> dict[str, int]:
    """Replace the quote tables with ``workbook``; return the number of rows written per table."""
    create_schema(engine)
    rows = _rows(workbook)
    with engine.begin() as connection:
        for table in _DELETE_ORDER:
            connection.execute(delete(table))
        for table in reversed(_DELETE_ORDER):
            if rows[table]:
                connection.execute(insert(table), rows[table])
    return {table.name: len(rows[table]) for table in reversed(_DELETE_ORDER)}

"""SQL schema for the cleaned quotes, planning, accounting entries, supplier invoices and old PDF quotes,
and their loading.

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

from app.domain.accounting import AccountingResult
from app.domain.invoices import ReadInvoice
from app.domain.old_quotes import OldQuote, OldQuoteCheck
from app.domain.planning import PlanningResult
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

# Installation planning. Not linked to `clients` by a foreign key: a planned client may have no quote.
poses = Table(
    "poses",
    metadata,
    Column("ligne_excel", Integer, primary_key=True),
    Column("semaine", Integer, nullable=False),
    Column("jour", Integer, nullable=False),
    Column("date_pose", Date, nullable=False, index=True),
    Column("jour_source", String(20), nullable=False),
    Column("equipe", Text, nullable=False),
    Column("equipe_source", String(100), nullable=False),
    Column("client_cle", String(200), nullable=False),
    Column("client_nom", String(200), nullable=False),
    Column("ville", String(100)),
    Column("ouvrage", String(200)),
    Column("ref_tarif", String(50)),
    Column("heures_prevues", Numeric(6, 2), nullable=False),
    Column("heures_reelles", Numeric(6, 2)),
    Column("note", Text),
)

poses_ecartees = Table(
    "poses_ecartees",
    metadata,
    Column("ligne_excel", Integer, primary_key=True),
    Column("motif", Text, nullable=False),
)

TEAM_SEPARATOR = " + "

# Accountant's export. Inconsistent entries are kept, with their anomalies.
ecritures = Table(
    "ecritures",
    metadata,
    Column("ligne", Integer, primary_key=True),
    Column("journal", String(2), nullable=False, index=True),
    Column("date_ecriture", Date, nullable=False),
    Column("compte", String(10), nullable=False),
    Column("compte_lib", String(100)),
    Column("piece", String(50)),
    Column("libelle", String(200), nullable=False),
    Column("debit", Numeric(12, 2)),
    Column("credit", Numeric(12, 2)),
    Column("client_cle", String(200)),
    Column("client_nom", String(200)),
)

ecriture_anomalies = Table(
    "ecriture_anomalies",
    metadata,
    Column("ligne", Integer, ForeignKey("ecritures.ligne"), primary_key=True),
    Column("code", String(30), primary_key=True),
)

ecritures_rejetees = Table(
    "ecritures_rejetees",
    metadata,
    Column("ligne", Integer, primary_key=True),
    Column("motif", Text, nullable=False),
)

# Scanned supplier invoices, as read by one reader (VLM by default), with the checks against Bruno's tariffs.
factures_fournisseurs = Table(
    "factures_fournisseurs",
    metadata,
    Column("fichier", String(40), primary_key=True),
    Column("lecteur", String(10), nullable=False),
    Column("fournisseur", String(200)),
    Column("numero", String(50)),
    Column("date_facture", Date),
    Column("total_ht", Numeric(12, 2)),
    Column("taux_tva", Numeric(5, 2)),
    Column("tva", Numeric(12, 2)),
    Column("total_ttc", Numeric(12, 2)),
    Column("total_ht_calcule", Numeric(12, 2)),
    Column("mentions", Text),
)

facture_lignes = Table(
    "facture_lignes",
    metadata,
    Column("fichier", String(40), ForeignKey("factures_fournisseurs.fichier"), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("ref", String(50), nullable=False),
    Column("designation", String(200)),
    Column("quantite", Numeric(10, 2)),
    Column("prix_unitaire_ht", Numeric(12, 2)),
    Column("total_ligne", Numeric(12, 2)),
    Column("ref_tarif", String(50)),
    Column("prix_tarif", Numeric(12, 2)),
    Column("ecart_pct", Numeric(6, 1)),
)

facture_anomalies = Table(
    "facture_anomalies",
    metadata,
    Column("fichier", String(40), ForeignKey("factures_fournisseurs.fichier"), primary_key=True),
    Column("rang", Integer, primary_key=True),
    Column("code", String(40), nullable=False),
    Column("detail", Text, nullable=False),
)

# Fields read right by each reader against the hand-typed ground truth, by family.
facture_comparaison = Table(
    "facture_comparaison",
    metadata,
    Column("lecteur", String(10), primary_key=True),
    Column("rang", Integer, primary_key=True),
    Column("famille", String(30), nullable=False),
    Column("justes", Integer, nullable=False),
    Column("total", Integer, nullable=False),
    Column("secondes_moy", Numeric(6, 2)),
)

# Step 10: old PDF quotes as printed, with the check result.
devis_anciens = Table(
    "devis_anciens",
    metadata,
    Column("fichier", String(60), primary_key=True),
    Column("numero", String(30)),
    Column("numero_canonique", String(20)),
    Column("client", String(200)),
    Column("ville", String(100)),
    Column("total_ht", Numeric(12, 2)),
    Column("taux_tva", Numeric(5, 2)),
    Column("tva", Numeric(12, 2)),
    Column("total_ttc", Numeric(12, 2)),
    Column("total_ht_calcule", Numeric(12, 2), nullable=False),
    Column("pose_libelle", String(200)),
    Column("pose_montant", Numeric(12, 2)),
    Column("attestation_manquante", Boolean, nullable=False),
)

devis_ancien_lignes = Table(
    "devis_ancien_lignes",
    metadata,
    Column("fichier", String(60), ForeignKey("devis_anciens.fichier"), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("quantite", Numeric(10, 2)),
    Column("designation", String(200), nullable=False),
    Column("montant_ht", Numeric(12, 2)),
)

devis_ancien_anomalies = Table(
    "devis_ancien_anomalies",
    metadata,
    Column("fichier", String(60), ForeignKey("devis_anciens.fichier"), primary_key=True),
    Column("rang", Integer, primary_key=True),
    Column("code", String(40), nullable=False),
    Column("detail", Text, nullable=False),
)

NOTES_SEPARATOR = " | "

# Children first, so deleting never breaks a foreign key.
_DELETE_ORDER = (devis_anomalies, devis_lignes, devis, clients, devis_ecartes, tarifs_perso)
_PLANNING_TABLES = (poses, poses_ecartees)
_ACCOUNTING_TABLES = (ecriture_anomalies, ecritures, ecritures_rejetees)
_INVOICE_TABLES = (facture_anomalies, facture_lignes, factures_fournisseurs, facture_comparaison)
_OLD_QUOTE_TABLES = (devis_ancien_anomalies, devis_ancien_lignes, devis_anciens)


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


def _replace(engine: Engine, delete_order: tuple[Table, ...], rows: dict[Table, list[dict]]) -> dict[str, int]:
    create_schema(engine)
    with engine.begin() as connection:
        for table in delete_order:
            connection.execute(delete(table))
        for table in reversed(delete_order):
            if rows[table]:
                connection.execute(insert(table), rows[table])
    return {table.name: len(rows[table]) for table in reversed(delete_order)}


def load_quotes(engine: Engine, workbook: QuoteWorkbook) -> dict[str, int]:
    """Replace the quote tables with ``workbook``; return the number of rows written per table."""
    return _replace(engine, _DELETE_ORDER, _rows(workbook))


def load_planning(engine: Engine, planning: PlanningResult) -> dict[str, int]:
    """Replace the planning tables with ``planning``; return the number of rows written per table."""
    rows = {
        poses: [
            {
                "ligne_excel": i.excel_row,
                "semaine": i.week,
                "jour": i.weekday,
                "date_pose": i.install_date,
                "jour_source": i.day_source,
                "equipe": TEAM_SEPARATOR.join(i.team),
                "equipe_source": i.team_source,
                "client_cle": i.client.key,
                "client_nom": i.client.name,
                "ville": i.city,
                "ouvrage": i.work,
                "ref_tarif": i.tariff_ref,
                "heures_prevues": i.planned_hours,
                "heures_reelles": i.actual_hours,
                "note": i.note,
            }
            for i in planning.installs
        ],
        poses_ecartees: [{"ligne_excel": r.excel_row, "motif": r.reason} for r in planning.rejected],
    }
    return _replace(engine, _PLANNING_TABLES, rows)


def load_accounting(engine: Engine, accounting: AccountingResult) -> dict[str, int]:
    """Replace the accounting tables with ``accounting``; return the number of rows written per table."""
    entries = accounting.entries
    rows = {
        ecritures: [
            {
                "ligne": e.line,
                "journal": e.journal,
                "date_ecriture": e.entry_date,
                "compte": e.account,
                "compte_lib": e.account_label,
                "piece": e.piece_ref,
                "libelle": e.label,
                "debit": e.debit,
                "credit": e.credit,
                "client_cle": e.client.key if e.client else None,
                "client_nom": e.client.name if e.client else None,
            }
            for e in entries
        ],
        ecriture_anomalies: [{"ligne": e.line, "code": code} for e in entries for code in e.anomalies],
        ecritures_rejetees: [{"ligne": r.line, "motif": r.reason} for r in accounting.rejected],
    }
    return _replace(engine, _ACCOUNTING_TABLES, rows)


def load_invoices(engine: Engine, invoices: list[ReadInvoice], comparison: list[dict]) -> dict[str, int]:
    """Replace the invoice tables; ``comparison`` rows are {reader, family, correct, fields, seconds}."""
    rows = {
        factures_fournisseurs: [
            {
                "fichier": r.file_id,
                "lecteur": r.reader,
                "fournisseur": r.invoice.supplier,
                "numero": r.invoice.number,
                "date_facture": r.invoice.date,
                "total_ht": r.invoice.total_ht,
                "taux_tva": r.invoice.vat_rate,
                "tva": r.invoice.vat,
                "total_ttc": r.invoice.total_ttc,
                "total_ht_calcule": r.check.computed_total_ht,
                "mentions": NOTES_SEPARATOR.join(r.invoice.notes) or None,
            }
            for r in invoices
        ],
        facture_lignes: [
            {
                "fichier": r.file_id,
                "position": check.position,
                "ref": line.ref,
                "designation": line.designation,
                "quantite": line.quantity,
                "prix_unitaire_ht": line.unit_price_ht,
                "total_ligne": check.line_total,
                "ref_tarif": check.tariff_ref,
                "prix_tarif": check.tariff_price,
                "ecart_pct": check.gap_pct,
            }
            for r in invoices
            for line, check in zip(r.invoice.lines, r.check.lines, strict=True)
        ],
        facture_anomalies: [
            {"fichier": r.file_id, "rang": rank, "code": a.code, "detail": a.detail}
            for r in invoices
            for rank, a in enumerate(r.check.anomalies, start=1)
        ],
        facture_comparaison: [
            {"lecteur": c["reader"], "rang": rank, "famille": c["family"], "justes": c["correct"],
             "total": c["fields"], "secondes_moy": c.get("seconds")}
            for rank, c in enumerate(comparison, start=1)
        ],
    }
    return _replace(engine, _INVOICE_TABLES, rows)


def load_old_quotes(engine: Engine, checked: list[tuple[OldQuote, OldQuoteCheck]]) -> dict[str, int]:
    """Replace the old quote tables with the read PDFs and their check results."""
    rows = {
        devis_anciens: [
            {
                "fichier": q.file_name,
                "numero": q.number,
                "numero_canonique": c.canonical_number,
                "client": q.client,
                "ville": q.city,
                "total_ht": q.total_ht,
                "taux_tva": q.vat_rate,
                "tva": q.vat,
                "total_ttc": q.total_ttc,
                "total_ht_calcule": c.computed_total_ht,
                "pose_libelle": q.install_label,
                "pose_montant": q.install_amount,
                "attestation_manquante": q.certificate_missing,
            }
            for q, c in checked
        ],
        devis_ancien_lignes: [
            {"fichier": q.file_name, "position": position, "quantite": line.quantity,
             "designation": line.label, "montant_ht": line.amount_ht}
            for q, _ in checked
            for position, line in enumerate(q.lines, start=1)
        ],
        devis_ancien_anomalies: [
            {"fichier": q.file_name, "rang": rank, "code": a.code, "detail": a.detail}
            for q, c in checked
            for rank, a in enumerate(c.anomalies, start=1)
        ],
    }
    return _replace(engine, _OLD_QUOTE_TABLES, rows)

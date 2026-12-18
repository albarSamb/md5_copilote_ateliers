"""Alert rules (step 7): pure functions on already loaded data.

Each alert names its rule, the record that triggered it (``ref``) and the compared values (``facts``).
Rule definitions: docs/etapes/07-alertes-anomalies.md.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.domain.agreements import agreement_in_force
from app.domain.catalog import Agreement
from app.domain.old_quotes import REDUCED_FOR_NON_PRIVATE, REDUCED_WITHOUT_CERTIFICATE

AGREEMENT_NOTICE_DAYS = 30
QUOTE_FOLLOW_UP_DAYS = 10
OVERRUN_RATIO = Decimal("0.20")
REDUCED_VAT_RATE = Decimal("5.5")
OPEN_STATUSES = ("envoye", "relance", "en_attente")
PERCENT_PRECISION = Decimal("0.1")

AGREEMENT_EXPIRED = "accord_expire"
AGREEMENT_EXPIRING = "accord_bientot_expire"
QUOTE_FOLLOW_UP = "devis_a_relancer"
REDUCED_VAT_WITHOUT_RGE = "tva_reduite_sans_rge"
INSTALL_OVERRUN = "pose_depassement"
MISSING_ACTUAL_HOURS = "pose_sans_heures_reelles"
INVOICE_ABOVE_TARIFF = "prix_facture_au_dessus_tarif"

# Display order and French labels of the rules.
RULE_LABELS = {
    AGREEMENT_EXPIRED: "Accords fournisseurs expirés",
    AGREEMENT_EXPIRING: f"Accords fournisseurs qui expirent dans moins de {AGREEMENT_NOTICE_DAYS} jours",
    QUOTE_FOLLOW_UP: f"Devis sans réponse depuis plus de {QUOTE_FOLLOW_UP_DAYS} jours",
    REDUCED_VAT_WITHOUT_RGE: "Devis à 5,5 % sans mention RGE : vérifier l'attestation",
    INSTALL_OVERRUN: f"Poses dépassant le prévu de plus de {OVERRUN_RATIO * 100:.0f} %",
    MISSING_ACTUAL_HOURS: "Poses passées sans heures réelles saisies",
    INVOICE_ABOVE_TARIFF: "Factures fournisseurs au-dessus du tarif de plus de 5 %",
    REDUCED_WITHOUT_CERTIFICATE: "Anciens devis à 5,5 % sans attestation de TVA réduite",
    REDUCED_FOR_NON_PRIVATE: "Anciens devis à TVA réduite pour un client non particulier",
}

STATUS_LABELS = {"envoye": "envoyé", "relance": "relancé", "en_attente": "en attente", "signe": "signé",
                 "perdu": "perdu", "a_refaire": "à refaire"}


@dataclass(frozen=True)
class Alert:
    rule: str
    ref: str
    message: str
    facts: dict = field(default_factory=dict)


@dataclass(frozen=True)
class QuoteFacts:
    number: str
    date: date | None
    client: str
    amount_ht: Decimal | None
    status: str | None
    reminders: int
    vat_rate: Decimal | None
    rge_mentioned: bool


@dataclass(frozen=True)
class InstallFacts:
    excel_row: int
    date: date
    client: str
    work: str | None
    planned_hours: Decimal
    actual_hours: Decimal | None


@dataclass(frozen=True)
class InvoicePriceFacts:
    """A ``prix_au_dessus_tarif`` anomaly of a stored supplier invoice (rule in app/domain/invoices.py)."""

    file_id: str
    number: str | None
    supplier: str | None
    date: date | None
    detail: str


@dataclass(frozen=True)
class OldQuoteVatFacts:
    """A reduced-VAT anomaly of a stored old PDF quote (rules in app/domain/old_quotes.py)."""

    rule: str
    file_name: str
    number: str | None
    client: str | None
    detail: str


def _day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _number(value: Decimal) -> str:
    return f"{value.normalize():f}".replace(".", ",")


def _euros(value: Decimal) -> str:
    text = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{text.removesuffix(',00')} €"


def _install_ref(install: InstallFacts) -> str:
    return f"ligne {install.excel_row}"


def agreement_alerts(agreements: list[Agreement], today: date) -> list[Alert]:
    """Agreements no longer in force, or in force with less than AGREEMENT_NOTICE_DAYS days left."""
    alerts = []
    for agreement in sorted(agreements, key=lambda a: (a.end_date, a.supplier)):
        if not agreement_in_force(agreement, today):
            reason = "désactivé" if agreement.active is False and agreement.end_date >= today else "expiré"
            alerts.append(Alert(
                AGREEMENT_EXPIRED, agreement.supplier,
                f"Accord {agreement.supplier} {reason} (fin le {_day(agreement.end_date)}) : "
                "remise non applicable sur les nouveaux achats.",
                {"end_date": agreement.end_date, "active": agreement.active},
            ))
            continue
        days_left = (agreement.end_date - today).days
        if days_left < AGREEMENT_NOTICE_DAYS:
            alerts.append(Alert(
                AGREEMENT_EXPIRING, agreement.supplier,
                f"Accord {agreement.supplier} : fin le {_day(agreement.end_date)}, dans {days_left} jours. "
                "À renégocier.",
                {"end_date": agreement.end_date, "days_left": days_left},
            ))
    return alerts


def quote_follow_up_alerts(quotes: list[QuoteFacts], today: date) -> list[Alert]:
    """Open quotes (sent, reminded, waiting) older than QUOTE_FOLLOW_UP_DAYS days, oldest first."""
    found = []
    for quote in quotes:
        if quote.status not in OPEN_STATUSES or quote.date is None:
            continue
        age = (today - quote.date).days
        if age > QUOTE_FOLLOW_UP_DAYS:
            found.append((age, quote))
    found.sort(key=lambda item: (-item[0], item[1].number))
    alerts = []
    for age, quote in found:
        amount = "montant absent" if quote.amount_ht is None else f"{_euros(quote.amount_ht)} HT"
        alerts.append(Alert(
            QUOTE_FOLLOW_UP, quote.number,
            f"Devis {quote.number} ({quote.client}, {amount}) du {_day(quote.date)}, il y a {age} jours : "
            f"{STATUS_LABELS[quote.status]}, {quote.reminders} relance(s).",
            {"client": quote.client, "date": quote.date, "age_days": age, "status": quote.status,
             "reminders": quote.reminders, "amount_ht": quote.amount_ht},
        ))
    return alerts


def reduced_vat_alerts(quotes: list[QuoteFacts]) -> list[Alert]:
    """Quotes at the reduced 5.5 % rate whose tracking sheet does not mention RGE."""
    alerts = []
    for quote in sorted(quotes, key=lambda q: q.number):
        if quote.vat_rate != REDUCED_VAT_RATE or quote.rge_mentioned:
            continue
        status = STATUS_LABELS.get(quote.status, "sans statut") if quote.status else "sans statut"
        alerts.append(Alert(
            REDUCED_VAT_WITHOUT_RGE, quote.number,
            f"Devis {quote.number} ({quote.client}, {status}) à 5,5 % sans mention RGE dans le suivi : "
            "vérifier que l'attestation de TVA réduite est jointe.",
            {"client": quote.client, "vat_rate": quote.vat_rate, "status": quote.status},
        ))
    return alerts


def install_overrun_alerts(installs: list[InstallFacts]) -> list[Alert]:
    """Installs whose actual hours exceed planned hours by more than OVERRUN_RATIO."""
    alerts = []
    for install in sorted(installs, key=lambda i: (i.date, i.excel_row)):
        if install.actual_hours is None or install.planned_hours <= 0:
            continue
        if install.actual_hours <= install.planned_hours * (1 + OVERRUN_RATIO):
            continue
        overrun = ((install.actual_hours - install.planned_hours) / install.planned_hours * 100).quantize(
            PERCENT_PRECISION, rounding=ROUND_HALF_UP)
        alerts.append(Alert(
            INSTALL_OVERRUN, _install_ref(install),
            f"Pose du {_day(install.date)} chez {install.client} ({install.work or 'ouvrage non précisé'}) : "
            f"{_number(install.actual_hours)} h au lieu de {_number(install.planned_hours)} h "
            f"(+{_number(overrun)} %).",
            {"client": install.client, "work": install.work, "date": install.date,
             "planned_hours": install.planned_hours, "actual_hours": install.actual_hours,
             "overrun_pct": overrun},
        ))
    return alerts


def missing_actual_alerts(installs: list[InstallFacts], today: date) -> list[Alert]:
    """Installs before today whose actual hours were never entered."""
    alerts = []
    for install in sorted(installs, key=lambda i: (i.date, i.excel_row)):
        if install.actual_hours is not None or install.date >= today:
            continue
        alerts.append(Alert(
            MISSING_ACTUAL_HOURS, _install_ref(install),
            f"Pose du {_day(install.date)} chez {install.client} ({install.work or 'ouvrage non précisé'}) : "
            f"heures réelles non saisies ({_number(install.planned_hours)} h prévues).",
            {"client": install.client, "work": install.work, "date": install.date,
             "planned_hours": install.planned_hours},
        ))
    return alerts


def invoice_price_alerts(anomalies: list[InvoicePriceFacts]) -> list[Alert]:
    """One alert per invoice line billed more than 5 % above Bruno's tariff, in the order given."""
    alerts = []
    for a in anomalies:
        dated = f" du {_day(a.date)}" if a.date else ""
        alerts.append(Alert(
            INVOICE_ABOVE_TARIFF, a.number or a.file_id,
            f"Facture {a.number or a.file_id} ({a.supplier or 'fournisseur illisible'}){dated} : {a.detail}.",
            {"file": a.file_id, "supplier": a.supplier, "date": a.date.isoformat() if a.date else None},
        ))
    return alerts


def old_quote_vat_alerts(anomalies: list[OldQuoteVatFacts]) -> list[Alert]:
    """One alert per reduced-VAT anomaly found on an old PDF quote, in the order given."""
    return [
        Alert(a.rule, a.number or a.file_name,
              f"Ancien devis {a.number or 'sans numéro'} ({a.client or 'client illisible'}, "
              f"fichier « {a.file_name} ») : {a.detail}.",
              {"file": a.file_name, "client": a.client})
        for a in anomalies
    ]

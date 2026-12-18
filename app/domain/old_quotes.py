"""Old PDF quotes (step 10): checks on what was printed. Pure functions, no tolerance: a printed quote is
right to the cent or wrong. Rule definitions: docs/etapes/10-vieux-devis.md.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.domain.quotes import Tariff, canonical_quote_number
from app.domain.text import normalize

CENT = Decimal("0.01")
REDUCED_RATE_WITH_CERTIFICATE = Decimal("5.5")
STANDARD_RATE = Decimal("20")

# Words naming a client that is not a private person. SCI is left out: an SCI can rent out homes (10 %).
NON_PRIVATE_WORDS = {"mairie", "commune", "sarl", "sas", "societe", "entreprise"}
# Words that do not identify a client in a file name.
NAME_STOP_WORDS = {"m", "mme", "mlle", "monsieur", "madame", "mairie", "commune", "de", "du", "des", "la", "le",
                   "les", "sci", "sarl", "sas", "societe", "entreprise"}

PRICE_DIFFERENT = "prix_different_du_tarif"
REDUCED_WITHOUT_CERTIFICATE = "tva_reduite_sans_attestation"
REDUCED_FOR_NON_PRIVATE = "tva_reduite_client_non_particulier"


@dataclass(frozen=True)
class OldQuoteLine:
    quantity: Decimal | None
    label: str
    amount_ht: Decimal | None


@dataclass(frozen=True)
class OldQuote:
    file_name: str
    number: str | None
    client: str | None
    city: str | None
    lines: tuple[OldQuoteLine, ...]
    install_label: str | None
    install_amount: Decimal | None
    total_ht: Decimal | None
    vat_rate: Decimal | None
    vat: Decimal | None
    total_ttc: Decimal | None
    certificate_missing: bool


@dataclass(frozen=True)
class TrackedQuote:
    number: str
    client: str
    amount_ht: Decimal | None
    vat_rate: Decimal | None


@dataclass(frozen=True)
class OldQuoteAnomaly:
    code: str
    detail: str


@dataclass(frozen=True)
class OldQuoteCheck:
    canonical_number: str | None
    computed_total_ht: Decimal
    anomalies: tuple[OldQuoteAnomaly, ...]


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def euros(value: Decimal) -> str:
    return f"{value:,.2f} €".replace(",", " ").replace(".", ",")


def percent(value: Decimal) -> str:
    return f"{value.normalize():f}".replace(".", ",") + " %"


def _number_anomalies(quote: OldQuote, tracked: list[TrackedQuote]) -> tuple[str | None, list[OldQuoteAnomaly]]:
    if not quote.number:
        return None, [OldQuoteAnomaly("numero_illisible", "numéro de devis absent")]
    try:
        canonical = canonical_quote_number(quote.number)
    except ValueError:
        return None, [OldQuoteAnomaly("numero_format_inconnu",
                                      f"numéro {quote.number} : format inconnu du suivi des devis")]
    known = next((t for t in tracked if t.number == canonical), None)
    if known is None:
        return canonical, [OldQuoteAnomaly("numero_absent_du_suivi", f"{canonical} absent du suivi des devis")]
    same_client = normalize(known.client) == normalize(quote.client)
    same_amount = known.amount_ht is not None and quote.total_ht is not None and known.amount_ht == quote.total_ht
    if same_client and same_amount:
        return canonical, []
    amount = euros(known.amount_ht) + " HT" if known.amount_ht is not None else "montant inconnu"
    rate = f", TVA {percent(known.vat_rate)}" if known.vat_rate is not None else ""
    return canonical, [OldQuoteAnomaly("numero_en_conflit",
                                       f"{canonical} existe dans le suivi pour {known.client} ({amount}{rate})")]


def _file_anomalies(quote: OldQuote) -> list[OldQuoteAnomaly]:
    if not quote.client:
        return []
    words = [w for w in normalize(quote.client).split() if w not in NAME_STOP_WORDS and len(w) > 1]
    file_words = set(normalize(quote.file_name).split())
    if not words or any(w in file_words for w in words):
        return []
    return [OldQuoteAnomaly("fichier_autre_client", f"fichier « {quote.file_name} », devis au nom de {quote.client}")]


def _line_anomalies(quote: OldQuote, tariffs: list[Tariff]) -> list[OldQuoteAnomaly]:
    if not quote.lines:
        return [OldQuoteAnomaly("aucune_ligne", "aucune ligne d'ouvrage lue")]
    by_label = {normalize(t.designation): t for t in tariffs if t.designation}
    anomalies = []
    for position, line in enumerate(quote.lines, start=1):
        if line.quantity is None:
            anomalies.append(OldQuoteAnomaly("ligne_incomplete", f"ligne {position} : quantité absente"))
            continue
        if line.amount_ht is None:
            anomalies.append(OldQuoteAnomaly("ligne_incomplete", f"ligne {position} : montant absent"))
            continue
        tariff = by_label.get(normalize(line.label))
        if tariff is None:
            anomalies.append(OldQuoteAnomaly("designation_hors_tarif",
                                             f"ligne {position} : « {line.label} » absente des tarifs"))
            continue
        if tariff.sale_price is None or line.quantity <= 0:
            continue
        unit = _cents(line.amount_ht / line.quantity)
        if unit != _cents(tariff.sale_price):
            anomalies.append(OldQuoteAnomaly(
                PRICE_DIFFERENT,
                f"ligne {position} {line.label} : {euros(unit)} l'unité pour un prix de vente de "
                f"{euros(tariff.sale_price)}"))
    return anomalies


def _total_anomalies(quote: OldQuote, computed: Decimal) -> list[OldQuoteAnomaly]:
    anomalies = []
    if quote.total_ht is not None and _cents(quote.total_ht) != computed:
        anomalies.append(OldQuoteAnomaly(
            "total_ht_incoherent", f"total HT imprimé {euros(quote.total_ht)}, somme des lignes {euros(computed)}"))
    if quote.total_ht is not None and quote.vat_rate is not None and quote.vat is not None:
        expected = _cents(quote.total_ht * quote.vat_rate / 100)
        if _cents(quote.vat) != expected:
            anomalies.append(OldQuoteAnomaly(
                "tva_incoherente", f"TVA imprimée {euros(quote.vat)}, {percent(quote.vat_rate)} de "
                                   f"{euros(quote.total_ht)} = {euros(expected)}"))
    if quote.total_ht is not None and quote.vat is not None and quote.total_ttc is not None:
        expected = _cents(quote.total_ht + quote.vat)
        if _cents(quote.total_ttc) != expected:
            anomalies.append(OldQuoteAnomaly(
                "ttc_incoherent", f"TTC imprimé {euros(quote.total_ttc)}, calculé {euros(expected)}"))
    return anomalies


def _vat_rule_anomalies(quote: OldQuote) -> list[OldQuoteAnomaly]:
    if quote.vat_rate is None or quote.vat_rate >= STANDARD_RATE:
        return []
    anomalies = []
    if quote.certificate_missing and quote.vat_rate == REDUCED_RATE_WITH_CERTIFICATE:
        anomalies.append(OldQuoteAnomaly(
            REDUCED_WITHOUT_CERTIFICATE,
            f"TVA {percent(quote.vat_rate)} alors que l'attestation de TVA réduite n'est pas fournie"))
    if quote.client and NON_PRIVATE_WORDS & set(normalize(quote.client).split()):
        anomalies.append(OldQuoteAnomaly(
            REDUCED_FOR_NON_PRIVATE,
            f"TVA {percent(quote.vat_rate)} pour {quote.client} : client non particulier, "
            f"{percent(STANDARD_RATE)} attendus sauf local d'habitation"))
    return anomalies


def check_old_quote(quote: OldQuote, tariffs: list[Tariff], tracked: list[TrackedQuote]) -> OldQuoteCheck:
    """Every anomaly of a printed quote, in a fixed order: number, file, lines, install, totals, VAT rules."""
    canonical, anomalies = _number_anomalies(quote, tracked)
    anomalies += _file_anomalies(quote)
    anomalies += _line_anomalies(quote, tariffs)
    if quote.install_label and quote.install_amount is None:
        anomalies.append(OldQuoteAnomaly("pose_non_chiffree", f"« {quote.install_label} » sans montant"))
    known = [line.amount_ht for line in quote.lines if line.amount_ht is not None]
    if quote.install_amount is not None:
        known.append(quote.install_amount)
    computed = _cents(sum(known, Decimal("0")))
    anomalies += _total_anomalies(quote, computed)
    anomalies += _vat_rule_anomalies(quote)
    return OldQuoteCheck(canonical_number=canonical, computed_total_ht=computed, anomalies=tuple(anomalies))

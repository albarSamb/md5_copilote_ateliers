"""Site note -> structured draft (step 11). The LLM only reads: it picks references from the given list,
copies quantities it sees and lists what is ambiguous. Every amount is computed by app/domain/pre_quote.py.
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.domain.catalog import Agreement, Product, Surcharge
from app.domain.pre_quote import DraftLine, QuoteContext
from app.graph.queries import CatalogRepository
from app.llm.client import LLMClient

MAX_NOTE_CHARS = 3000
CATALOG_LIMIT = 200

NOTE_PROMPT = """Tu lis une note de visite de chantier d'un menuisier (Ateliers Michel) pour préparer un pré-devis.
Tu ne calcules aucun prix, aucune TVA, aucune majoration : le code s'en charge.

Produits du référentiel (référence | catégorie | fournisseur | désignation | dimensions) :
{catalog}

Réponds uniquement par un objet JSON :
{{"client": "nom du client ou null",
  "ouvrages": [{{"description": "ce que dit la note, en clair", "ref": "référence du référentiel ou null",
                 "quantite": nombre ou null}}],
  "contexte": {{"logement_plus_2_ans": true, false ou null, "usage": "habitation", "professionnel" ou null,
               "etage_sans_ascenseur": true ou false, "depose_totale": true ou false, "hyper_centre": true ou false}},
  "a_confirmer": ["question courte pour Bruno"]}}

Abréviations de Bruno : "fen" = fenêtre, "2v" = 2 vantaux, "1v" = 1 vantail, "PF" = porte-fenêtre,
"PE" = porte d'entrée, "VR" = volet roulant, "baie" = baie vitrée coulissante, "élec" = motorisé.

Règles :
- Un ouvrage par type de produit ; "3 VR" = quantité 3 ; un produit au singulier sans nombre ("baie 240",
  "la porte d'entrée") = quantité 1 ; un pluriel sans nombre ("les volets") = quantité null (n'invente jamais).
- "ref" : une référence de la liste, du même type (fenêtre, baie, porte d'entrée, volet roulant...) et du même
  matériau que le produit NEUF (l'ancien menuisier déposé ne compte pas). Couleur, dimensions ou nombre de vantaux
  différents : garde la référence la plus proche et ajoute un point à confirmer. ref null seulement si aucun produit
  de ce type et de ce matériau n'existe (ex. volet battant, fenêtre cintrée) ou si le matériau n'est pas dit.
- Logement : une année de construction ou "maison ancienne" suffit pour true ; rien dans la note : null.
- Usage : "habitation" pour une maison, un appartement ou des logements ; "professionnel" pour un local
  commercial, des bureaux ; null si la note ne permet pas de le dire ou mêle les deux (ajoute alors un point à confirmer).
- etage_sans_ascenseur : 2e étage ou plus sans ascenseur, ou accès difficile demandant de porter à la main.
- depose_totale : seulement si la note dit de déposer l'ancien dormant ; "dépose ok" ambigu = false + point à confirmer.
- a_confirmer : 6 points au plus, seulement ce qui change le prix, la TVA ou la faisabilité : produit ou
  matériau incertain, quantité manquante, écart avec la référence choisie, ce que la note marque "?".
- Un ouvrage remis à plus tard ("on verra plus tard") n'est pas un ouvrage : mets-le dans a_confirmer.
"""


class NoteReadError(ValueError):
    """The model's answer is not a usable draft."""


class _WorkOut(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    ref: str | None = None
    quantite: float | int | str | None = None


class _ContextOut(BaseModel):
    logement_plus_2_ans: bool | None = None
    usage: Literal["habitation", "professionnel"] | None = None
    # null means the note does not say: no surcharge.
    etage_sans_ascenseur: bool | None = False
    depose_totale: bool | None = False
    hyper_centre: bool | None = False


class _NoteOut(BaseModel):
    client: str | None = Field(default=None, max_length=200)
    ouvrages: list[_WorkOut] = Field(default_factory=list, max_length=30)
    contexte: _ContextOut = Field(default_factory=_ContextOut)
    a_confirmer: list[str] = Field(default_factory=list, max_length=30)


USAGE_CODES = {"habitation": "residential", "professionnel": "professional"}


@dataclass(frozen=True)
class NoteDraft:
    client: str | None
    lines: tuple[DraftLine, ...]
    context: QuoteContext
    questions: tuple[str, ...]


def _quantity(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).replace(",", ".").strip())
    except InvalidOperation:
        return None


def catalog_lines(products: list[Product]) -> str:
    return "\n".join(f"{p.ref} | {p.category} | {p.supplier} | {p.designation or ''} | {p.dimensions or ''}"
                     for p in products)


def parse_note_answer(content: str | None) -> NoteDraft:
    """Validate the model's JSON answer (fenced or not); references are checked later by the pricing."""
    match = re.search(r"\{.*\}", (content or "").strip(), re.DOTALL)
    if not match:
        raise NoteReadError("Réponse du modèle sans objet JSON")
    try:
        data = _NoteOut.model_validate(json.loads(match.group()))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise NoteReadError(f"Réponse du modèle invalide : {exc}") from exc
    context = QuoteContext(
        dwelling_over_2_years=data.contexte.logement_plus_2_ans,
        usage=USAGE_CODES.get(data.contexte.usage) if data.contexte.usage else None,
        floor_without_lift=bool(data.contexte.etage_sans_ascenseur),
        full_removal=bool(data.contexte.depose_totale),
        city_centre=bool(data.contexte.hyper_centre),
    )
    lines = tuple(
        DraftLine(description=w.description.strip(), ref=(w.ref or "").strip().upper() or None,
                  quantity=_quantity(w.quantite))
        for w in data.ouvrages
    )
    questions = tuple(q.strip() for q in data.a_confirmer if q and q.strip())
    client = data.client.strip() if data.client and data.client.strip() else None
    return NoteDraft(client=client, lines=lines, context=context, questions=questions)


READ_ATTEMPTS = 2


def read_note(note: str, llm: LLMClient, products: list[Product]) -> NoteDraft:
    """One more attempt when the answer is not usable (the model sometimes answers empty)."""
    text = note.strip()
    if not text:
        raise ValueError("Note vide")
    if len(text) > MAX_NOTE_CHARS:
        raise ValueError(f"Note trop longue (plus de {MAX_NOTE_CHARS} caractères)")
    messages = [
        {"role": "system", "content": NOTE_PROMPT.format(catalog=catalog_lines(products))},
        {"role": "user", "content": text},
    ]
    for attempt in range(1, READ_ATTEMPTS + 1):
        try:
            return parse_note_answer(llm.chat(messages, []).content)
        except NoteReadError:
            if attempt == READ_ATTEMPTS:
                raise
    raise AssertionError("unreachable")


# ---------- Referential from the graph ----------

def _decimal(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def load_referential(repository: CatalogRepository) -> tuple[list[Product], list[Surcharge], list[Agreement]]:
    products = [
        Product(ref=r["ref"], category=r["category"], supplier=r["supplier"], designation=r.get("designation"),
                dimensions=r.get("dimensions"), purchase_price_ht=_decimal(r.get("purchase_price_ht")),
                margin_coef=_decimal(r.get("margin_coef")), base_sale_price_ht=_decimal(r.get("base_sale_price_ht")),
                install_hours=_decimal(r.get("install_hours")), hourly_rate_ht=_decimal(r.get("hourly_rate_ht")),
                perf_value=_decimal(r.get("perf_value")), perf_indicator=r.get("perf_indicator"),
                source=r.get("source"))
        for r in repository.search_products("", CATALOG_LIMIT)
    ]
    surcharges = [
        Surcharge(code=r["code"], label=r.get("label"), condition=r.get("condition"),
                  install_time_pct=_decimal(r["install_time_pct"]), mention=r.get("mention"), source=r.get("source"))
        for r in repository.list_surcharges()
    ]
    agreements = [
        Agreement(supplier=r["supplier"], active=r["active"], discount_pct=_decimal(r["discount_pct"]),
                  end_date=r["end_date"])
        for r in repository.list_agreements()
    ]
    return sorted(products, key=lambda p: p.ref), surcharges, agreements

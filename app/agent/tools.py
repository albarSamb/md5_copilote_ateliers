"""Tools offered to the LLM. Each one reads the graph and applies domain code.

The site context (dwelling age, usage) is taken from the request, never from LLM arguments,
so the model cannot guess a value that changes the VAT rate.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, Field, StrictStr, ValidationError, field_validator

from app.domain.vat import SiteContext
from app.graph.queries import CatalogRepository
from app.services import (
    ProductNotFound,
    RuleMissing,
    agreements_on,
    extra_install_hours,
    product_vat,
)

MAX_SEARCH_RESULTS = 10
AGREEMENTS_SOURCE = "Accords_Fournisseurs (référentiel Ateliers Michel)"
CATALOG_SOURCE = "Grille_Tarifs_Fournisseurs (référentiel Ateliers Michel)"


@dataclass(frozen=True)
class AskContext:
    dwelling_over_2_years: bool | None = None
    usage: str | None = None


@dataclass(frozen=True)
class Source:
    kind: str
    ref: str
    label: str
    # Verbatim quote mention for VAT rules: shown as is, never rewritten by the LLM.
    detail: str | None = None


@dataclass(frozen=True)
class ToolResult:
    content: dict
    sources: tuple[Source, ...] = ()
    warnings: tuple[str, ...] = ()
    missing_context: tuple[str, ...] = ()


class _SearchArgs(BaseModel):
    query: StrictStr = Field("", max_length=100)
    limit: int = Field(MAX_SEARCH_RESULTS, ge=1, le=MAX_SEARCH_RESULTS)


class _RefArgs(BaseModel):
    ref: StrictStr = Field(min_length=1, max_length=50)


class _AgreementsArgs(BaseModel):
    # A field named "date" would shadow the date type: alias it.
    on: date | None = Field(None, alias="date")


def _blank_to_none(value: object) -> object:
    # Models sometimes send "" for an optional argument: it means "not given".
    if isinstance(value, str) and not value.strip():
        return None
    return value


class _SurchargesArgs(BaseModel):
    ref: StrictStr | None = Field(None, min_length=1, max_length=50)

    _blank_ref = field_validator("ref", mode="before")(_blank_to_none)


class _RulesArgs(BaseModel):
    code: StrictStr | None = Field(None, min_length=1, max_length=50)

    _blank_code = field_validator("code", mode="before")(_blank_to_none)


def _function(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


DEFINITIONS = [
    _function(
        "search_products",
        "Cherche des produits du référentiel (référence, désignation, catégorie ou fournisseur). "
        "Renvoie prix d'achat et de vente HT, coefficient de marge, temps de pose, taux horaire "
        "et performance thermique.",
        {"query": {"type": "string", "description": "Texte à chercher, par exemple « volet » ou « K-Line »"}},
        ["query"],
    ),
    _function(
        "get_product_vat",
        "Taux de TVA applicable à un produit pour le chantier en cours, avec la règle, la mention "
        "obligatoire du devis et la source réglementaire. Le contexte du chantier est fourni "
        "automatiquement.",
        {"ref": {"type": "string", "description": "Référence exacte du produit, par exemple VR-SOLAIRE-BUB-08"}},
        ["ref"],
    ),
    _function(
        "list_agreements",
        "Accords fournisseurs (remise négociée, date de fin) et s'ils sont en vigueur à une date.",
        {"date": {"type": "string", "description": "Date AAAA-MM-JJ, aujourd'hui si absente"}},
        [],
    ),
    _function(
        "list_surcharges",
        "Majorations du temps de pose (dépose totale, étage sans ascenseur, hyper-centre). "
        "Avec une référence de produit, renvoie aussi les heures supplémentaires calculées.",
        {"ref": {"type": "string", "description": "Référence du produit (facultatif)"}},
        [],
    ),
    _function(
        "get_vat_rules",
        "Règles de TVA et d'éligibilité RGE : condition, seuil technique, taux, mention obligatoire "
        "du devis et source réglementaire.",
        {
            "code": {
                "type": "string",
                "description": "Code de la règle, par exemple RGE-PORTE-03. Ne pas renseigner pour obtenir "
                "toutes les règles avec les catégories auxquelles elles s'appliquent.",
            }
        },
        [],
    ),
]


def _error(message: str) -> ToolResult:
    return ToolResult(content={"error": message})


class Toolbox:
    def __init__(self, repository: CatalogRepository, context: AskContext, today: date) -> None:
        self._repository = repository
        self._context = context
        self._today = today
        self._handlers: dict[str, tuple[type[BaseModel], Callable[[BaseModel], ToolResult]]] = {
            "search_products": (_SearchArgs, self._search_products),
            "get_product_vat": (_RefArgs, self._get_product_vat),
            "list_agreements": (_AgreementsArgs, self._list_agreements),
            "list_surcharges": (_SurchargesArgs, self._list_surcharges),
            "get_vat_rules": (_RulesArgs, self._get_vat_rules),
        }

    def definitions(self) -> list[dict]:
        return DEFINITIONS

    def run(self, name: str, raw_arguments: str) -> ToolResult:
        """Execute a tool call. Invalid calls return an error for the LLM instead of raising."""
        if name not in self._handlers:
            return _error(f"Outil inconnu : {name}")
        schema, handler = self._handlers[name]
        try:
            arguments = json.loads(raw_arguments or "{}")
        except json.JSONDecodeError:
            return _error("Arguments illisibles : JSON attendu")
        if not isinstance(arguments, dict):
            return _error("Arguments illisibles : objet JSON attendu")
        try:
            parsed = schema.model_validate(arguments)
        except ValidationError as exc:
            return _error(f"Arguments invalides : {exc.errors(include_url=False, include_input=False)}")
        return handler(parsed)

    def _search_products(self, args: _SearchArgs) -> ToolResult:
        products = [dict(p) for p in self._repository.search_products(args.query, args.limit)]
        # Only the best matches are cited: weaker matches are context, not evidence.
        scores = [p.pop("match_score", None) for p in products]
        best = max((s for s in scores if s is not None), default=None)
        cited = [p for p, s in zip(products, scores) if best is None or s == best]
        return ToolResult(
            content={"products": products},
            sources=tuple(Source("catalogue", p["ref"], p["source"] or CATALOG_SOURCE) for p in cited),
        )

    def _get_product_vat(self, args: _RefArgs) -> ToolResult:
        missing = tuple(
            field
            for field in ("dwelling_over_2_years", "usage")
            if getattr(self._context, field) is None
        )
        if missing:
            return ToolResult(content={"error": "missing_context", "missing": list(missing)}, missing_context=missing)
        site = SiteContext(dwelling_over_2_years=self._context.dwelling_over_2_years, usage=self._context.usage)
        try:
            vat = product_vat(self._repository, args.ref, site)
        except ProductNotFound:
            return _error(f"Produit introuvable : {args.ref}")
        except RuleMissing as exc:
            return _error(f"Règle {exc} absente du référentiel")
        return ToolResult(
            content=vat,
            sources=(Source("regle_tva", vat["rule_code"], vat["source"], vat["mention"]),),
            warnings=tuple(vat["warnings"]),
        )

    def _list_agreements(self, args: _AgreementsArgs) -> ToolResult:
        day = args.on or self._today
        agreements = agreements_on(self._repository, day)
        return ToolResult(
            content={"date": day.isoformat(), "agreements": agreements},
            sources=tuple(Source("accord", a["supplier"], AGREEMENTS_SOURCE) for a in agreements),
        )

    def _list_surcharges(self, args: _SurchargesArgs) -> ToolResult:
        surcharges = [dict(s) for s in self._repository.list_surcharges()]
        sources = [Source("majoration", s["code"], s["source"], s["mention"]) for s in surcharges]
        content: dict = {"surcharges": surcharges}
        if args.ref is not None:
            product = self._repository.get_product(args.ref)
            if product is None:
                return _error(f"Produit introuvable : {args.ref}")
            hours = product["install_hours"]
            if hours is None:
                return _error(f"Temps de pose non renseigné pour {product['ref']}")
            for surcharge in surcharges:
                surcharge["extra_hours"] = extra_install_hours(hours, surcharge["install_time_pct"])
            content["product"] = {"ref": product["ref"], "install_hours": hours}
            content["note"] = "Chaque majoration est calculée séparément ; leur cumul n'est pas défini par le référentiel."
            sources.append(Source("catalogue", product["ref"], product["source"] or CATALOG_SOURCE))
        return ToolResult(content=content, sources=tuple(sources))

    def _get_vat_rules(self, args: _RulesArgs) -> ToolResult:
        rules = self._repository.list_vat_rules()
        if args.code is not None:
            rules = [r for r in rules if r["code"].upper() == args.code.strip().upper()]
            if not rules:
                return _error(f"Règle inconnue : {args.code}")
        return ToolResult(
            content={"rules": rules},
            sources=tuple(Source("regle_tva", r["code"], r["source"], r["mention"]) for r in rules),
        )

"""Step 12: rows already cleaned in Postgres, turned into graph nodes and links.

Bruno's quotes, poses and invoices use his own tariff articles (bought from distributors);
the catalogue in Neo4j holds manufacturers' products. ARTICLE_TO_PRODUCT bridges the two.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from app.domain.quotes import _SUPPLIERS  # same canonical names as the tariff sheet
from app.domain.text import normalize

Row = Mapping[str, object]

# Validated with Bruno on 18/12/2026. FEN-ALU-1V and VB-BOIS have no catalogue product.
ARTICLE_TO_PRODUCT = {
    "FEN-PVC-2V": "PVC-FEN-CONF-04",
    "PF-PVC": "PVC-PORTE-FEN-05",
    "BAIE-ALU-240": "KL-BAIE-ALU-02",
    "PE-ALU": "KL-PORTE-ALU-03",
    "VR-ELEC": "VR-ELEC-SOMFY-09",
    "FEN-BOIS-2V": "BOIS-FEN-CHENE-06",
}


@dataclass(frozen=True)
class GraphLinks:
    clients: list[dict] = field(default_factory=list)
    quotes: list[dict] = field(default_factory=list)
    quote_articles: list[dict] = field(default_factory=list)
    articles: list[dict] = field(default_factory=list)
    sites: list[dict] = field(default_factory=list)
    site_articles: list[dict] = field(default_factory=list)
    invoices: list[dict] = field(default_factory=list)
    invoice_articles: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def unknown_products(mapping: Mapping[str, str], product_refs: Iterable[str]) -> list[str]:
    """Catalogue refs the mapping points to but the catalogue does not hold."""
    known = set(product_refs)
    return sorted({target for target in mapping.values() if target not in known})


def distributor_of(printed: str | None) -> str | None:
    words = normalize(printed).split()
    return _SUPPLIERS.get(words[0]) if words else None


def _num(value: object) -> float | None:
    # The Neo4j driver has no Decimal type.
    return None if value is None else float(value)


def _sum(values: Sequence[Decimal | None]) -> float | None:
    known = [value for value in values if value is not None]
    return float(sum(known)) if known else None


def _max(values: Sequence[Decimal | None]) -> float | None:
    known = [value for value in values if value is not None]
    return float(max(known)) if known else None


def _articles(tariffs: Sequence[Row]) -> list[dict]:
    return [
        {
            "ref": row["ref"],
            "designation": row["designation"],
            "purchase_price_ht": _num(row["prix_achat_ht"]),
            "distributor": distributor_of(row["fournisseur"]),
            "product_ref": ARTICLE_TO_PRODUCT.get(row["ref"]),
        }
        for row in tariffs
    ]


def _quote_articles(quote_lines: Sequence[Row], known_refs: set[str], skipped: list[str]) -> list[dict]:
    counts: dict[tuple[str, str], int] = {}
    for line in quote_lines:
        ref = line["ref_tarif"]
        if ref not in known_refs:
            skipped.append(f"Devis {line['numero']}, ligne {line['position']} : article {ref or 'absent'} inconnu")
            continue
        key = (line["numero"], ref)
        counts[key] = counts.get(key, 0) + 1
    return [{"number": number, "ref": ref, "lines": lines} for (number, ref), lines in counts.items()]


def _sites(
    poses: Sequence[Row], known_refs: set[str], skipped: list[str]
) -> tuple[list[dict], list[dict], list[dict]]:
    """Sites, their articles, and clients known only from the planning."""
    sites: dict[str, dict] = {}
    planning_clients: dict[str, dict] = {}
    groups: dict[tuple[str, str], list[Row]] = {}
    for pose in poses:
        client_key, city = pose["client_cle"], pose["ville"]
        site_key = f"{client_key}|{city or ''}"
        sites.setdefault(site_key, {"key": site_key, "client_key": client_key, "city": city})
        planning_clients.setdefault(client_key, {"key": client_key, "name": pose["client_nom"], "type": None})
        ref = pose["ref_tarif"]
        if ref not in known_refs:
            skipped.append(f"Pose chez {pose['client_nom']} ({city or 'ville absente'}) : article {ref or 'absent'} inconnu")
            continue
        groups.setdefault((site_key, ref), []).append(pose)

    site_articles = []
    for (site_key, ref), group in groups.items():
        measured = [pose for pose in group if pose["heures_reelles"] is not None]
        site_articles.append(
            {
                "site_key": site_key,
                "ref": ref,
                "poses": len(group),
                "planned_hours": float(sum(pose["heures_prevues"] for pose in group)),
                "measured_planned_hours": float(sum(pose["heures_prevues"] for pose in measured)),
                "actual_hours": float(sum(pose["heures_reelles"] for pose in measured)) if measured else None,
            }
        )
    return list(sites.values()), site_articles, list(planning_clients.values())


def _invoices(invoices: Sequence[Row], skipped: list[str]) -> list[dict]:
    rows = []
    for invoice in invoices:
        distributor = distributor_of(invoice["fournisseur"])
        if distributor is None:
            skipped.append(f"Facture {invoice['fichier']} : distributeur {invoice['fournisseur'] or 'absent'} inconnu")
        rows.append(
            {
                "file": invoice["fichier"],
                "distributor": distributor,
                "number": invoice["numero"],
                "date": invoice["date_facture"],
                "total_ht": _num(invoice["total_ht"]),
            }
        )
    return rows


def _invoice_articles(invoice_lines: Sequence[Row], known_refs: set[str], skipped: list[str]) -> list[dict]:
    groups: dict[tuple[str, str], list[Row]] = {}
    for line in invoice_lines:
        ref = line["ref_tarif"]
        if ref not in known_refs:
            skipped.append(f"Facture {line['fichier']} : article {ref or 'absent'} inconnu")
            continue
        groups.setdefault((line["fichier"], ref), []).append(line)
    return [
        {
            "file": file,
            "ref": ref,
            "quantity": _sum([line["quantite"] for line in group]),
            "max_unit_price_ht": _max([line["prix_unitaire_ht"] for line in group]),
            # The worst gap to Bruno's tariff is the one worth a look.
            "max_gap_pct": _max([line["ecart_pct"] for line in group]),
        }
        for (file, ref), group in groups.items()
    ]


def build_links(
    *,
    clients: Sequence[Row],
    quotes: Sequence[Row],
    quote_lines: Sequence[Row],
    tariffs: Sequence[Row],
    poses: Sequence[Row],
    invoices: Sequence[Row],
    invoice_lines: Sequence[Row],
) -> GraphLinks:
    skipped: list[str] = []
    known_refs = {row["ref"] for row in tariffs}

    client_rows = [{"key": row["cle"], "name": row["nom"], "type": row["type"]} for row in clients]
    sites, site_articles, planning_clients = _sites(poses, known_refs, skipped)
    known_clients = {row["key"] for row in client_rows}
    client_rows += [client for client in planning_clients if client["key"] not in known_clients]

    return GraphLinks(
        clients=client_rows,
        quotes=[
            {
                "number": row["numero"],
                "client_key": row["client_cle"],
                "date": row["date_devis"],
                "amount_ht": _num(row["montant_ht"]),
                "status": row["statut"],
            }
            for row in quotes
        ],
        quote_articles=_quote_articles(quote_lines, known_refs, skipped),
        articles=_articles(tariffs),
        sites=sites,
        site_articles=site_articles,
        invoices=_invoices(invoices, skipped),
        invoice_articles=_invoice_articles(invoice_lines, known_refs, skipped),
        skipped=skipped,
    )

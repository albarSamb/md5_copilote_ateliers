"""Time the pre-quote on the 4 fictive site notes (issue #11): note -> priced draft, against the 75 min per quote.

Measures reading (LLM) + pricing (code), not Bruno's review. Calls the LLM once per note; reads the graph.

Usage:
    python -m eval.time_pre_quotes [--model openai/gpt-oss-20b]
"""

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from app.agent.note_reader import NoteReadError, load_referential, read_note
from app.config import get_settings
from app.domain.pre_quote import price_pre_quote
from app.graph.queries import Neo4jCatalogRepository
from app.llm.client import LLMError, OpenAICompatibleClient
from app.routers.pre_devis import _input_dict, pricing_dict

DEFAULT_NOTES = Path("data/raw/3-Donnees-Ateliers-Michel-FICTIF/05-Notes-de-chantier")
DEFAULT_OUTPUT = Path("eval")
MANUAL_MINUTES = 75  # Bruno's time per quote, from the kit
HEADER_MARK = "[DONNÉES FICTIVES"


def note_text(path: Path) -> str:
    """The note without the 'fictive data' banner line."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.startswith(HEADER_MARK)).strip()


def _euros(value) -> str:
    return "—" if value is None else f"{value:,.2f} €".replace(",", " ").replace(".", ",")


def report(rows: list[dict], model: str, day: date) -> str:
    lines = [f"# Pré-devis sur les 4 notes de chantier — {day:%d/%m/%Y}", "",
             "Généré par `python -m eval.time_pre_quotes` : ne pas modifier à la main.", "",
             f"Modèle de lecture : `{model}`. Chiffrage par le code (référentiel du graphe). "
             f"Temps mesuré : lecture de la note + chiffrage, hors relecture de Bruno. "
             f"Référence : {MANUAL_MINUTES} min par devis saisi à la main (kit).", "",
             "| Note | Client | Ouvrages | Chiffrés | Total HT | Total TTC | Points à confirmer | Temps |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['note']} | erreur : {r['error']} | | | | | | |")
            continue
        p = r["pricing"]
        priced = sum(1 for line in p["lines"] if line["total_ht"] is not None)
        lines.append(f"| {r['note']} | {r['input']['client'] or '—'} | {len(p['lines'])} | {priced} "
                     f"| {_euros(p['total_ht'])} | {_euros(p['total_ttc'])} "
                     f"| {len(r['input']['questions']) + len(p['warnings'])} | {r['seconds']:.1f} s |")
    for r in rows:
        if "error" in r:
            continue
        # The note itself stays out of the repository (pack data, decision D5): only what was read from it.
        lines += ["", f"## {r['note']}", ""]
        lines += [f"- {line['description']} → `{line['ref'] or 'aucun produit'}` × "
                  f"{line['quantity'] if line['quantity'] is not None else '?'} : {_euros(line['total_ht'])}"
                  for line in r["pricing"]["lines"]]
        context = r["input"]["context"]
        lines.append(f"- Contexte : logement > 2 ans {context['dwelling_over_2_years']}, usage {context['usage']}, "
                     f"majorations {', '.join(r['pricing']['surcharges']) or 'aucune'}")
        lines += [f"- À confirmer : {q}" for q in r["input"]["questions"]]
        lines += [f"- Alerte du chiffrage : {w}" for w in r["pricing"]["warnings"]]
    return "\n".join(lines) + "\n"


def rewrite_report(output: Path) -> None:
    """Rebuild the Markdown report from the saved JSON, without calling the LLM."""
    data = json.loads((output / "pre_devis_notes.json").read_text(encoding="utf-8"))
    for row in data["notes"]:
        row.pop("text", None)
    (output / "pre_devis_notes.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "pre_devis_notes.md").write_text(
        report(data["notes"], data["model"], date.fromisoformat(data["date"])), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--notes", type=Path, default=DEFAULT_NOTES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model", default=None, help="defaults to LLM_MODEL")
    args = parser.parse_args(argv)

    settings = get_settings()
    if not settings.groq_api_key:
        print("GROQ_API_KEY absent", file=sys.stderr)
        return 1
    model = args.model or settings.llm_model
    llm = OpenAICompatibleClient(api_key=settings.groq_api_key, model=model, base_url=settings.llm_base_url)
    products, surcharges, agreements = load_referential(Neo4jCatalogRepository())
    day = date.today()
    rows = []
    for path in sorted(args.notes.glob("*.txt")):
        text = note_text(path)
        started = time.perf_counter()
        try:
            draft = read_note(text, llm, products)
        except (NoteReadError, LLMError) as exc:
            rows.append({"note": path.stem, "error": str(exc)[:120]})
            continue
        result = price_pre_quote(draft.lines, draft.context, products, surcharges, agreements, day)
        seconds = time.perf_counter() - started
        rows.append({"note": path.stem, "seconds": round(seconds, 2),
                     "input": _input_dict(draft.client, draft.context, draft.lines, draft.questions),
                     "pricing": pricing_dict(result)})
        print(f"{path.stem} : {len(draft.lines)} ouvrages, {seconds:.1f} s")

    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "pre_devis_notes.json").write_text(
        json.dumps({"date": day.isoformat(), "model": model, "manual_minutes": MANUAL_MINUTES, "notes": rows},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "pre_devis_notes.md").write_text(report(rows, model, day), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

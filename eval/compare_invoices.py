"""Compare VLM and classic OCR on the scanned supplier invoices (issue #9).

Reads every scan, extracts it with both readers, scores each field against the hand-typed ground truth
(eval/factures_verite.json) and writes:
- eval/factures_extraites.json: the extractions (used by scripts/load_invoices.py, no new model call);
- eval/factures_comparaison.md and .json: the comparison.

Usage (calls the Groq API once per scan for the VLM):
    python -m eval.compare_invoices
"""

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from app.config import get_settings
from app.domain.invoices import FieldScore, compare_extraction
from app.ingest.invoices import (
    IMAGE_SUFFIXES,
    InvoiceReadError,
    invoice_from_dict,
    invoice_id,
    invoice_to_dict,
    read_with_ocr,
    read_with_vlm,
)
from app.llm.client import LLMError, OpenAICompatibleClient

DEFAULT_SCANS = Path("data/raw/3-Donnees-Ateliers-Michel-FICTIF/03-Factures-fournisseurs-scannees")
DEFAULT_TRUTH = Path("eval/factures_verite.json")
DEFAULT_OUTPUT = Path("eval")
DEFAULT_VLM_MODEL = "qwen/qwen3.8-27b"
READERS = ("vlm", "ocr")


def load_truth(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {item["id"]: item for item in data["invoices"]}


FAMILIES = (
    ("en-tête", lambda f: f in ("fournisseur", "numéro", "date")),
    ("totaux", lambda f: f in ("total HT", "TVA", "total TTC")),
    ("mentions", lambda f: f == "mentions"),
    ("références", lambda f: f.endswith("référence")),
    ("quantités", lambda f: f.endswith("quantité")),
    ("prix unitaires", lambda f: f.endswith("prix unitaire")),
)


def score_table(results: dict[str, dict[str, list[FieldScore]]]) -> list[dict]:
    """Per reader: correct fields out of total, overall and by field family."""
    rows = []
    for reader in READERS:
        scores = [s for by_reader in results.values() for s in by_reader.get(reader, [])]
        families = []
        for name, belongs in FAMILIES:
            own = [s for s in scores if belongs(s.field)]
            families.append({"family": name, "correct": sum(s.ok for s in own), "fields": len(own)})
        rows.append({"reader": reader, "correct": sum(s.ok for s in scores), "fields": len(scores),
                     "families": families})
    return rows


def report(results, timings, errors, day: date, model: str) -> str:
    lines = [f"# Factures scannées : VLM contre OCR classique — {day:%d/%m/%Y}", "",
             "Généré par `python -m eval.compare_invoices` : ne pas modifier à la main.", "",
             f"VLM : `{model}` (Groq). OCR : `rapidocr-onnxruntime` + remise en forme par position "
             "(`app/ingest/invoices.py`). Vérité terrain : `eval/factures_verite.json`.", "",
             "| Lecteur | Champs justes | En-tête | Totaux | Mentions | Références | Quantités | Prix unitaires "
             "| Temps moyen |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in score_table(results):
        mean = timings.get(row["reader"])
        cells = " | ".join(f"{f['correct']}/{f['fields']}" for f in row["families"])
        lines.append(f"| {row['reader'].upper()} | {row['correct']}/{row['fields']} | {cells} "
                     f"| {'—' if mean is None else f'{mean:.1f} s'} |")
    if errors:
        lines += ["", "Erreurs de lecture : " + " ; ".join(errors)]
    lines += ["", "## Champs faux", ""]
    for scan, by_reader in results.items():
        for reader, scores in by_reader.items():
            wrong = [s for s in scores if not s.ok]
            text = ", ".join(f"{s.field} (attendu {s.expected}, lu {s.found})" for s in wrong) or "aucun"
            lines.append(f"- **{scan} · {reader.upper()}** : {text}")
    return "\n".join(lines) + "\n"


def extract_all(scans: list[Path], llm, engine) -> tuple[dict, list[str]]:
    """Read every scan with both readers; keep the timing of each read."""
    extracted, errors = {}, []
    for scan in scans:
        key = invoice_id(scan)
        extracted[key] = {"file_id": key, "seconds": {}}
        for reader, read in (("vlm", lambda p: read_with_vlm(p, llm)), ("ocr", lambda p: read_with_ocr(p, engine))):
            started = time.perf_counter()
            try:
                invoice = read(scan)
            except (InvoiceReadError, LLMError) as exc:
                errors.append(f"{key} {reader} : {exc}")
                continue
            extracted[key]["seconds"][reader] = round(time.perf_counter() - started, 2)
            extracted[key][reader] = invoice_to_dict(invoice)
    return extracted, errors


def score(extracted: dict, truth: dict[str, dict]) -> tuple[dict, dict[str, float | None]]:
    results, timings = {}, {reader: [] for reader in READERS}
    for key, item in extracted.items():
        results[key] = {}
        for reader in READERS:
            if reader in item.get("seconds", {}):
                timings[reader].append(item["seconds"][reader])
            if reader in item and key in truth:
                results[key][reader] = compare_extraction(invoice_from_dict(item[reader]),
                                                          invoice_from_dict(truth[key]))
    return results, {r: (round(sum(t) / len(t), 2) if t else None) for r, t in timings.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scans", type=Path, default=DEFAULT_SCANS)
    parser.add_argument("--truth", type=Path, default=DEFAULT_TRUTH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model", default=DEFAULT_VLM_MODEL)
    parser.add_argument("--rescore", action="store_true",
                        help="re-score the saved extractions, without reading the scans again")
    args = parser.parse_args(argv)

    truth = load_truth(args.truth)
    saved_path = args.output / "factures_extraites.json"
    day = date.today()
    if args.rescore:
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
        extracted = {item["file_id"]: item for item in saved["invoices"]}
        errors, model = saved.get("errors", []), saved["vlm_model"]
    else:
        settings = get_settings()
        if not settings.groq_api_key:
            print("GROQ_API_KEY absent", file=sys.stderr)
            return 1
        from rapidocr_onnxruntime import RapidOCR

        llm = OpenAICompatibleClient(api_key=settings.groq_api_key, model=args.model,
                                     base_url=settings.llm_base_url, timeout=90)
        scans = sorted(p for p in args.scans.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
        extracted, errors = extract_all(scans, llm, RapidOCR())
        model = args.model
        args.output.mkdir(parents=True, exist_ok=True)
        saved_path.write_text(json.dumps({"date": day.isoformat(), "vlm_model": model, "errors": errors,
                                          "invoices": list(extracted.values())},
                                         ensure_ascii=False, indent=2), encoding="utf-8")

    results, timings = score(extracted, truth)
    if args.rescore:
        # Extractions saved before per-scan timing was kept carry only the measured means.
        timings = {r: timings[r] if timings[r] is not None else saved.get("mean_seconds", {}).get(r)
                   for r in READERS}
    (args.output / "factures_comparaison.md").write_text(report(results, timings, errors, day, model),
                                                         encoding="utf-8")
    (args.output / "factures_comparaison.json").write_text(json.dumps({
        "date": day.isoformat(), "vlm_model": model, "summary": score_table(results),
        "mean_seconds": timings, "errors": errors,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in score_table(results):
        print(f"{row['reader']} : {row['correct']}/{row['fields']} champs justes, {timings[row['reader']]} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

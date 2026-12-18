"""Evaluate the copilot on Bruno's questions (issue #8).

Each question is asked to:
- the copilot (graph tools) with each model given in --models;
- the reference asked by the kit: the same LLM with the whole referential spreadsheet pasted in the
  prompt and no tool (--baseline-model).

Usage (calls the Groq API and reads Neo4j; settings from .env):
    python -m eval.run_eval
    python -m eval.run_eval --models openai/gpt-oss-120b,openai/gpt-oss-20b --baseline-model openai/gpt-oss-120b
    python -m eval.run_eval --rescore      # score eval/results.json again, no API call
"""

import argparse
import json
import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.agent.copilot import answer_question
from app.agent.tools import AskContext, Toolbox
from app.config import get_settings
from app.ingest.excel import read_sheet
from app.ingest.referentiel import SHEETS
from app.llm.client import LLMClient, OpenAICompatibleClient

DEFAULT_QUESTIONS = Path("eval/questions.json")
DEFAULT_OUTPUT = Path("eval/results")
DEFAULT_WORKBOOK = Path("data/raw/2-Referentiels-Ateliers-Michel.xlsx")
DEFAULT_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")
DEFAULT_BASELINE_MODEL = "openai/gpt-oss-120b"
MAX_QUESTIONS_BYTES = 100_000
BASELINE_PREFIX = "tableur"

BASELINE_PROMPT = """Tu es le copilote de Bruno, menuisier RGE (Ateliers Michel, près d'Angers).
Réponds en français, de façon courte et concrète, uniquement à partir du tableur ci-dessous.
Cite la référence du produit, le code de la règle ou le nom du fournisseur sur lequel tu t'appuies.
Date du jour : {today}.

{spreadsheet}"""

USAGE_LABELS = {"residential": "habitation", "professional": "local professionnel"}


# ---------- Questions file ----------

class ContextIn(BaseModel):
    dwelling_over_2_years: bool | None = None
    usage: Literal["residential", "professional"] | None = None


class SourceIn(BaseModel):
    kind: Literal["catalogue", "regle_tva", "accord", "majoration"]
    ref: str = Field(min_length=1, max_length=50)


class QuestionIn(BaseModel):
    id: str = Field(min_length=1, max_length=10)
    question: str = Field(min_length=1, max_length=500)
    context: ContextIn = Field(default_factory=ContextIn)
    expected: list[list[str]] = Field(min_length=1)
    source: SourceIn


class QuestionsFile(BaseModel):
    questions: list[QuestionIn] = Field(min_length=1, max_length=50)


def load_questions(path: Path) -> list[QuestionIn]:
    """Read and validate the questions file (size, schema, unique ids)."""
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.stat().st_size > MAX_QUESTIONS_BYTES:
        raise ValueError(f"Fichier de questions trop gros (> {MAX_QUESTIONS_BYTES} octets)")
    try:
        questions = QuestionsFile.model_validate(json.loads(path.read_text(encoding="utf-8"))).questions
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"Fichier de questions invalide : {exc}") from exc
    ids = [q.id for q in questions]
    if len(set(ids)) != len(ids):
        raise ValueError("Identifiants de questions en double")
    if any(not group or not all(alt.strip() for alt in group) for q in questions for group in q.expected):
        raise ValueError("Réponse attendue vide")
    return questions


# ---------- Scoring (pure) ----------

HYPHENS = str.maketrans({char: "-" for char in "‐‑‒–—−"})


def normalize(text: str) -> str:
    """Lower case, no spaces of any kind, any hyphen read as "-", decimal comma read as a point."""
    return "".join(text.lower().split()).translate(HYPHENS).replace(",", ".")


def is_correct(answer: str, expected: list[list[str]]) -> bool:
    """Every group must appear in the answer; one alternative of a group is enough."""
    text = normalize(answer)
    return all(any(normalize(alternative) in text for alternative in group) for group in expected)


def cites(expected: SourceIn, sources: list[tuple[str, str]], answer: str, structured: bool) -> bool:
    """The copilot must return the source itself; the baseline can only quote it in its text."""
    if structured:
        return (expected.kind, expected.ref) in sources
    return normalize(expected.ref) in normalize(answer)


# ---------- Runs ----------

@dataclass(frozen=True)
class Run:
    question_id: str
    config: str
    answer: str
    correct: bool
    cited: bool
    latency_ms: int
    tokens: int
    error: str | None = None


def context_sentence(context: ContextIn) -> str:
    parts = []
    if context.dwelling_over_2_years is not None:
        parts.append(f"logement achevé depuis plus de 2 ans : {'oui' if context.dwelling_over_2_years else 'non'}")
    if context.usage is not None:
        parts.append(f"type de local : {USAGE_LABELS[context.usage]}")
    return f"Chantier : {' ; '.join(parts)}." if parts else ""


def run_copilot(question: QuestionIn, llm: LLMClient, repository, today: date) -> Run:
    config = llm.model
    try:
        toolbox = Toolbox(repository, AskContext(**question.context.model_dump()), today=today)
        answer = answer_question(question.question, llm, toolbox)
    except Exception as exc:  # one failed question must not stop the evaluation
        return Run(question.id, config, "", False, False, 0, 0, error=f"{type(exc).__name__}: {exc}")
    sources = [(source.kind, source.ref) for source in answer.sources]
    return Run(question.id, config, answer.text, is_correct(answer.text, question.expected),
               cites(question.source, sources, answer.text, structured=True), answer.latency_ms, answer.tokens)


def run_baseline(question: QuestionIn, llm: LLMClient, system_prompt: str,
                 clock: Callable[[], float] = time.perf_counter) -> Run:
    config = f"{BASELINE_PREFIX} · {llm.model}"
    content = " ".join(part for part in (context_sentence(question.context), question.question) if part)
    started = clock()
    try:
        reply = llm.chat([{"role": "system", "content": system_prompt}, {"role": "user", "content": content}], [])
    except Exception as exc:
        return Run(question.id, config, "", False, False, 0, 0, error=f"{type(exc).__name__}: {exc}")
    text = (reply.content or "").strip()
    return Run(question.id, config, text, is_correct(text, question.expected),
               cites(question.source, [], text, structured=False), round((clock() - started) * 1000), reply.tokens)


def spreadsheet_text(workbook: Path) -> str:
    """The referential sheets as plain text, as Bruno would paste them in a prompt."""
    blocks = []
    for sheet in SHEETS:
        rows = read_sheet(workbook, sheet)
        if not rows:
            continue
        headers = [key for key in rows[0] if key != "ligne"]
        lines = [";".join(headers)] + [";".join("" if row.get(h) is None else str(row.get(h)) for h in headers)
                                       for row in rows]
        blocks.append(f"Feuille {sheet}\n" + "\n".join(lines))
    return "\n\n".join(blocks)


# ---------- Report ----------

def summary(runs: list[Run]) -> list[dict]:
    configs = list(dict.fromkeys(run.config for run in runs))
    rows = []
    for config in configs:
        own = [run for run in runs if run.config == config]
        latencies = [run.latency_ms for run in own if run.error is None]
        rows.append({
            "config": config,
            "questions": len(own),
            "correct": sum(run.correct for run in own),
            "cited": sum(run.cited for run in own),
            "errors": sum(run.error is not None for run in own),
            "median_latency_ms": round(statistics.median(latencies)) if latencies else None,
            "tokens": sum(run.tokens for run in own),
        })
    return rows


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def report_markdown(runs: list[Run], questions: list[QuestionIn], day: date) -> str:
    lines = [f"# Évaluation du copilote — {day.strftime('%d/%m/%Y')}", "",
             "Généré par `python -m eval.run_eval` : ne pas modifier à la main.", "",
             "| Configuration | Réponses justes | Source citée | Erreurs | Latence médiane | Tokens |",
             "| --- | --- | --- | --- | --- | --- |"]
    for row in summary(runs):
        latency = "—" if row["median_latency_ms"] is None else f"{row['median_latency_ms'] / 1000:.1f} s"
        lines.append(f"| {row['config']} | {row['correct']}/{row['questions']} | {row['cited']}/{row['questions']} "
                     f"| {row['errors']} | {latency} | {row['tokens']} |")
    configs = list(dict.fromkeys(run.config for run in runs))
    lines += ["", "## Détail (juste / source citée)", "",
              "| Question | " + " | ".join(configs) + " |", "| --- |" + " --- |" * len(configs)]
    by_key = {(run.question_id, run.config): run for run in runs}
    for question in questions:
        cells = []
        for config in configs:
            run = by_key.get((question.id, config))
            cells.append("—" if run is None else ("erreur" if run.error else
                         f"{'✔' if run.correct else '✘'} / {'✔' if run.cited else '✘'}"))
        lines.append(f"| {question.id} {_cell(question.question)} | " + " | ".join(cells) + " |")
    lines += ["", "## Réponses", ""]
    for run in runs:
        text = run.error or run.answer
        lines.append(f"- **{run.question_id} · {run.config}** : {_cell(text)}")
    return "\n".join(lines) + "\n"


def write_results(runs: list[Run], questions: list[QuestionIn], day: date, output: Path) -> tuple[Path, Path]:
    output.parent.mkdir(parents=True, exist_ok=True)
    markdown, raw = output.with_suffix(".md"), output.with_suffix(".json")
    markdown.write_text(report_markdown(runs, questions, day), encoding="utf-8")
    raw.write_text(json.dumps({"date": day.isoformat(), "summary": summary(runs),
                               "runs": [asdict(run) for run in runs]}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    return markdown, raw


def rescore(raw: Path, questions: list[QuestionIn]) -> tuple[date, list[Run]]:
    """Score saved answers again, without calling the LLM.

    The copilot's structured sources are not saved: its source score is kept as it was.
    """
    saved = json.loads(raw.read_text(encoding="utf-8"))
    by_id = {question.id: question for question in questions}
    runs = []
    for item in saved["runs"]:
        run = Run(**item)
        question = by_id.get(run.question_id)
        if question is None or run.error is not None:
            runs.append(run)
            continue
        baseline = run.config.startswith(BASELINE_PREFIX)
        runs.append(Run(run.question_id, run.config, run.answer, is_correct(run.answer, question.expected),
                        cites(question.source, [], run.answer, structured=False) if baseline else run.cited,
                        run.latency_ms, run.tokens))
    return date.fromisoformat(saved["date"]), runs


# ---------- Command line ----------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--models", default=",".join(DEFAULT_MODELS))
    parser.add_argument("--baseline-model", default=DEFAULT_BASELINE_MODEL)
    parser.add_argument("--rescore", action="store_true", help="score the saved answers again, no LLM call")
    args = parser.parse_args(argv)

    questions = load_questions(args.questions)
    if args.rescore:
        day, runs = rescore(args.output.with_suffix(".json"), questions)
        markdown, raw = write_results(runs, questions, day, args.output)
        for row in summary(runs):
            print(f"{row['config']} : {row['correct']}/{row['questions']} justes, {row['cited']} sources")
        print(f"Résultats renotés : {markdown} et {raw}")
        return 0
    settings = get_settings()
    if not settings.groq_api_key:
        print("GROQ_API_KEY absent", file=sys.stderr)
        return 1

    # Imported here: the scoring functions above stay usable without the Neo4j driver configured.
    from app.graph.neo4j_client import close_driver, get_driver
    from app.graph.queries import Neo4jCatalogRepository

    if get_driver() is None:
        print("Neo4j non configuré (NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD)", file=sys.stderr)
        return 1
    today = date.today()

    def client(model: str) -> OpenAICompatibleClient:
        return OpenAICompatibleClient(api_key=settings.groq_api_key, model=model, base_url=settings.llm_base_url)

    runs: list[Run] = []
    try:
        repository = Neo4jCatalogRepository()
        for model in [m.strip() for m in args.models.split(",") if m.strip()]:
            llm = client(model)
            for question in questions:
                runs.append(run_copilot(question, llm, repository, today))
                print(f"{question.id} {model} : juste={runs[-1].correct} source={runs[-1].cited}")
        system_prompt = BASELINE_PROMPT.format(today=today.isoformat(), spreadsheet=spreadsheet_text(args.workbook))
        llm = client(args.baseline_model)
        for question in questions:
            runs.append(run_baseline(question, llm, system_prompt))
            print(f"{question.id} {runs[-1].config} : juste={runs[-1].correct} source={runs[-1].cited}")
    finally:
        close_driver()

    markdown, raw = write_results(runs, questions, today, args.output)
    for row in summary(runs):
        print(f"{row['config']} : {row['correct']}/{row['questions']} justes, {row['cited']} sources, "
              f"{row['errors']} erreurs")
    print(f"Résultats : {markdown} et {raw}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

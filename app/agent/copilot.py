"""Agent loop: the LLM chooses tools and writes the answer; sources come from tool results only."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.agent.tools import Source, Toolbox
from app.llm.client import LLMClient

MAX_QUESTION_LENGTH = 500
MAX_TOOL_ROUNDS = 4

SYSTEM_PROMPT = """Tu es le copilote de Bruno, menuisier RGE (Ateliers Michel, près d'Angers).
Réponds en français, de façon courte et concrète.

Règles :
- Pour toute information sur les produits, prix, temps de pose, TVA, règles RGE, mentions de devis, majorations ou accords fournisseurs, appelle les outils. N'invente aucune valeur.
- Si la question nomme un produit sans sa référence, cherche-le avec search_products avant de demander une précision à Bruno.
- Ne calcule jamais toi-même un prix, un taux de TVA ou une durée : reprends les valeurs renvoyées par les outils.
- Pour un taux de TVA, indique le code de la règle et reprends les alertes.
- Si un outil renvoie une erreur, corrige l'appel ou demande une précision à Bruno.
- Si la question porte sur autre chose que le référentiel (devis, comptabilité, planning, sujet sans rapport), dis que tu ne peux pas encore y répondre.
- Les sources sont ajoutées automatiquement sous ta réponse : ne fabrique pas de références."""

CONTEXT_QUESTIONS = {
    "dwelling_over_2_years": "le logement est-il achevé depuis plus de 2 ans ?",
    "usage": "s'agit-il d'une habitation ou d'un local professionnel ?",
}
MISSING_CONTEXT_TEXT = (
    "Pour calculer la TVA, il me manque des informations sur le chantier : {questions} "
    "Renseignez-les au-dessus de la question, puis reposez-la."
)
NO_CONCLUSION_TEXT = (
    "Je n'ai pas pu conclure avec les informations du référentiel. Reformulez ou précisez la question."
)
EMPTY_ANSWER_TEXT = "Je n'ai pas de réponse à proposer. Reformulez la question."


@dataclass(frozen=True)
class ToolTrace:
    name: str
    arguments: dict


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[Source, ...]
    warnings: tuple[str, ...]
    missing_context: tuple[str, ...]
    grounded: bool
    tool_calls: tuple[ToolTrace, ...]
    model: str
    tokens: int
    latency_ms: int


def _parse_arguments(raw: str) -> dict:
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {"raw": raw}
    return parsed if isinstance(parsed, dict) else {"raw": raw}


def validate_question(question: object) -> str:
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question vide")
    if len(question) > MAX_QUESTION_LENGTH:
        raise ValueError(f"Question trop longue (> {MAX_QUESTION_LENGTH} caractères)")
    return question.strip()


def answer_question(
    question: str,
    llm: LLMClient,
    toolbox: Toolbox,
    clock: Callable[[], float] = time.perf_counter,
) -> Answer:
    text = validate_question(question)
    started = clock()
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]
    sources: dict[tuple[str, str], Source] = {}
    warnings: list[str] = []
    traces: list[ToolTrace] = []
    tokens = 0

    def finish(answer_text: str, *, grounded: bool, missing: tuple[str, ...] = (), keep_sources: bool = True) -> Answer:
        return Answer(
            text=answer_text,
            sources=tuple(sources.values()) if keep_sources else (),
            warnings=tuple(warnings) if keep_sources else (),
            missing_context=missing,
            grounded=grounded,
            tool_calls=tuple(traces),
            model=llm.model,
            tokens=tokens,
            latency_ms=round((clock() - started) * 1000),
        )

    for _ in range(MAX_TOOL_ROUNDS):
        reply = llm.chat(messages, toolbox.definitions())
        tokens += reply.tokens
        if not reply.tool_calls:
            final = (reply.content or "").strip() or EMPTY_ANSWER_TEXT
            return finish(final, grounded=bool(sources))

        assistant: dict = {
            "role": "assistant",
            "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                for c in reply.tool_calls
            ],
        }
        if reply.content:
            assistant["content"] = reply.content
        messages.append(assistant)

        missing: list[str] = []
        for call in reply.tool_calls:
            result = toolbox.run(call.name, call.arguments)
            traces.append(ToolTrace(call.name, _parse_arguments(call.arguments)))
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result.content, ensure_ascii=False, default=str),
                }
            )
            for source in result.sources:
                sources.setdefault((source.kind, source.ref), source)
            warnings.extend(w for w in result.warnings if w not in warnings)
            missing.extend(m for m in result.missing_context if m not in missing)

        # Missing site context: stop here with a fixed question, so the LLM cannot guess it.
        if missing:
            questions = " ; ".join(CONTEXT_QUESTIONS[m] for m in missing)
            return finish(
                MISSING_CONTEXT_TEXT.format(questions=questions),
                grounded=False,
                missing=tuple(missing),
                keep_sources=False,
            )

    return finish(NO_CONCLUSION_TEXT, grounded=False, keep_sources=False)

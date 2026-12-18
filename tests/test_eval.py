"""Evaluation script: questions file, scoring, runs with doubles (no network), report."""

import json
from datetime import date

import pytest
from openpyxl import Workbook

from app.llm.client import LLMError, LLMReply, ToolCall
from eval import run_eval
from eval.run_eval import (
    QuestionIn,
    Run,
    cites,
    context_sentence,
    is_correct,
    load_questions,
    normalize,
    report_markdown,
    run_baseline,
    run_copilot,
    spreadsheet_text,
    summary,
    write_results,
)
from tests.test_copilot import ScriptedLLM, _call
from tests.test_referentiel_api import FakeRepository

TODAY = date(2026, 12, 18)

QUESTION = QuestionIn.model_validate({
    "id": "Q3",
    "question": "Quelle TVA pour le volet roulant solaire Bubendorff ?",
    "context": {"dwelling_over_2_years": True, "usage": "residential"},
    "expected": [["10%"]],
    "source": {"kind": "regle_tva", "ref": "TVA-RENO-STD-05"},
})


def _clock(*values):
    ticks = iter(values)
    return lambda: next(ticks)


# ---------- Questions file ----------

def test_the_versioned_questions_file_is_valid():
    questions = load_questions(run_eval.DEFAULT_QUESTIONS)

    assert len(questions) == 10
    assert [q.id for q in questions] == [f"Q{n}" for n in range(1, 11)]


def _write(tmp_path, payload):
    path = tmp_path / "questions.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_load_questions_rejects_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_questions(tmp_path / "absent.json")


@pytest.mark.parametrize("payload", [
    {"questions": []},
    {"questions": [{"id": "Q1", "question": "", "expected": [["1"]], "source": {"kind": "accord", "ref": "K"}}]},
    {"questions": [{"id": "Q1", "question": "?", "expected": [["1"]], "source": {"kind": "inconnu", "ref": "K"}}]},
    {"questions": [{"id": "Q1", "question": "?", "expected": [[" "]], "source": {"kind": "accord", "ref": "K"}}]},
    {"questions": [{"id": "Q1", "question": "?", "expected": [["1"]], "source": {"kind": "accord", "ref": "K"}},
                   {"id": "Q1", "question": "?", "expected": [["1"]], "source": {"kind": "accord", "ref": "K"}}]},
])
def test_load_questions_rejects_an_invalid_file(tmp_path, payload):
    with pytest.raises(ValueError):
        load_questions(_write(tmp_path, payload))


def test_load_questions_rejects_a_file_that_is_not_json(tmp_path):
    path = tmp_path / "questions.json"
    path.write_text("questions: [", encoding="utf-8")

    with pytest.raises(ValueError):
        load_questions(path)


# ---------- Scoring ----------

def test_normalize_removes_spaces_and_reads_decimal_comma():
    assert normalize("4,5 h") == "4.5h"
    assert normalize("TVA à 5,5 %") == "tvaà5.5%"


def test_normalize_reads_unicode_hyphens_as_hyphen():
    # Models write "K‑Line" or "278‑0 bis A" with a non-breaking hyphen (U+2011).
    assert normalize("K‑Line, art. 278‑0 bis A, RGE‐FEN‑01") == "k-line.art.278-0bisa.rge-fen-01"
    assert is_correct("K‑Line 8 %", [["k-line"], ["8%"]])
    assert cites(QUESTION.source, [], "règle TVA‑RENO‑STD‑05", structured=False)


def test_is_correct_needs_every_group_and_one_alternative():
    assert is_correct("Pose : 4,5 heures.", [["4.5h", "4.5heure"]])
    assert is_correct("K-Line 8 %, Deceuninck 5 %", [["k-line"], ["8%"]])
    assert not is_correct("K-Line 8 %", [["k-line"], ["deceuninck"]])
    assert not is_correct("", [["10%"]])


def test_cites_checks_structured_sources_or_the_text():
    expected = QUESTION.source

    assert cites(expected, [("regle_tva", "TVA-RENO-STD-05")], "", structured=True)
    assert not cites(expected, [("regle_tva", "RGE-VOLET-04")], "TVA-RENO-STD-05", structured=True)
    assert cites(expected, [], "règle TVA-RENO-STD-05", structured=False)
    assert not cites(expected, [], "TVA à 10 %", structured=False)


def test_context_sentence():
    assert context_sentence(QUESTION.context) == (
        "Chantier : logement achevé depuis plus de 2 ans : oui ; type de local : habitation.")
    assert context_sentence(QuestionIn.model_validate(
        {"id": "Q", "question": "?", "expected": [["1"]], "source": {"kind": "accord", "ref": "K"}}).context) == ""


# ---------- Runs ----------

def test_run_copilot_scores_answer_and_sources():
    llm = ScriptedLLM([
        LLMReply(content=None, tool_calls=(_call("get_product_vat", {"ref": "VR-SOLAIRE-BUB-08"}),), tokens=100),
        LLMReply(content="TVA à 10 % (règle TVA-RENO-STD-05).", tool_calls=(), tokens=50),
    ])

    run = run_copilot(QUESTION, llm, FakeRepository(), TODAY)

    assert (run.config, run.correct, run.cited, run.tokens, run.error) == ("fake-model", True, True, 150, None)


def test_run_copilot_keeps_going_after_an_llm_error():
    class Failing:
        model = "fake-model"

        def chat(self, messages, tools):
            raise LLMError("quota")

    run = run_copilot(QUESTION, Failing(), FakeRepository(), TODAY)

    assert (run.correct, run.cited) == (False, False)
    assert run.error == "LLMError: quota"


def test_run_baseline_sends_the_spreadsheet_without_tools():
    llm = ScriptedLLM([LLMReply(content="10 % (TVA-RENO-STD-05)", tool_calls=(), tokens=900)])

    run = run_baseline(QUESTION, llm, "PROMPT AVEC TABLEUR", clock=_clock(0.0, 2.0))

    assert llm.calls[0]["tools"] == []
    assert llm.calls[0]["messages"][0] == {"role": "system", "content": "PROMPT AVEC TABLEUR"}
    assert llm.calls[0]["messages"][1]["content"].startswith("Chantier : logement achevé")
    assert (run.config, run.correct, run.cited, run.latency_ms, run.tokens) == (
        "tableur · fake-model", True, True, 2000, 900)


def test_spreadsheet_text_lists_every_sheet(tmp_path):
    workbook = Workbook()
    workbook.active.title = run_eval.SHEETS[0]
    workbook.active.append(["Ref", "Prix"])
    workbook.active.append(["A-1", 435])
    for name in run_eval.SHEETS[1:]:
        sheet = workbook.create_sheet(name)
        sheet.append(["Code"])
        sheet.append([f"{name}-1"])
    path = tmp_path / "ref.xlsx"
    workbook.save(path)

    text = spreadsheet_text(path)

    assert f"Feuille {run_eval.SHEETS[0]}\nRef;Prix\nA-1;435" in text
    assert all(f"Feuille {name}" in text for name in run_eval.SHEETS)


# ---------- Report ----------

RUNS = [
    Run("Q1", "m1", "435 €", True, True, 1000, 100),
    Run("Q2", "m1", "", False, False, 0, 0, error="LLMError: quota"),
    Run("Q1", "tableur · m1", "435 € | ref", True, False, 3000, 900),
    Run("Q2", "tableur · m1", "4 h", False, False, 5000, 900),
]
QUESTIONS = [
    QuestionIn.model_validate({"id": f"Q{n}", "question": f"Question {n} ?", "expected": [["1"]],
                               "source": {"kind": "accord", "ref": "K"}})
    for n in (1, 2)
]


def test_summary_counts_per_configuration():
    assert summary(RUNS) == [
        {"config": "m1", "questions": 2, "correct": 1, "cited": 1, "errors": 1, "median_latency_ms": 1000,
         "tokens": 100},
        {"config": "tableur · m1", "questions": 2, "correct": 1, "cited": 0, "errors": 0, "median_latency_ms": 4000,
         "tokens": 1800},
    ]


def test_report_markdown_has_summary_detail_and_answers():
    text = report_markdown(RUNS, QUESTIONS, TODAY)

    assert "# Évaluation du copilote — 18/12/2026" in text
    assert "| m1 | 1/2 | 1/2 | 1 | 1.0 s | 100 |" in text
    assert "| Q1 Question 1 ? | ✔ / ✔ | ✔ / ✘ |" in text
    assert "| Q2 Question 2 ? | erreur | ✘ / ✘ |" in text
    assert "435 € \\| ref" in text


def test_write_results_writes_markdown_and_json(tmp_path):
    markdown, raw = write_results(RUNS, QUESTIONS, TODAY, tmp_path / "out" / "results")

    assert markdown.read_text(encoding="utf-8").startswith("# Évaluation")
    assert json.loads(raw.read_text(encoding="utf-8"))["summary"][0]["config"] == "m1"


def test_rescore_scores_saved_answers_again_without_llm(tmp_path):
    questions = [QuestionIn.model_validate({"id": "Q1", "question": "?", "expected": [["k-line"]],
                                            "source": {"kind": "accord", "ref": "K-Line"}})]
    saved = [
        Run("Q1", "m1", "K‑Line 8 %", False, True, 1000, 100),
        Run("Q1", "tableur · m1", "Accord K‑Line", False, False, 2000, 900),
        Run("Q1", "m2", "", False, False, 0, 0, error="LLMError: quota"),
    ]
    _, raw = write_results(saved, questions, TODAY, tmp_path / "results")

    day, runs = run_eval.rescore(raw, questions)

    assert day == TODAY
    assert [(r.config, r.correct, r.cited, r.error) for r in runs] == [
        ("m1", True, True, None), ("tableur · m1", True, True, None), ("m2", False, False, "LLMError: quota")]


def test_main_without_api_key_fails(monkeypatch, capsys):
    monkeypatch.setattr(run_eval, "get_settings", lambda: type("S", (), {"groq_api_key": None})())

    assert run_eval.main([]) == 1
    assert "GROQ_API_KEY absent" in capsys.readouterr().err

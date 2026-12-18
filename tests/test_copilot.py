"""Specification of the agent loop, with a scripted LLM double (no network)."""

import json

import pytest

from app.agent.copilot import MAX_QUESTION_LENGTH, MAX_TOOL_ROUNDS, answer_question
from app.agent.tools import AskContext, Toolbox
from app.llm.client import LLMError, LLMReply, ToolCall
from tests.test_agent_tools import FULL_CONTEXT, TODAY
from tests.test_referentiel_api import FakeRepository


class ScriptedLLM:
    model = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages, tools):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        if not self.replies:
            raise AssertionError("LLM called more often than scripted")
        return self.replies.pop(0)


def _call(name, args, call_id="call_1"):
    return ToolCall(id=call_id, name=name, arguments=json.dumps(args))


def _tools(context=FULL_CONTEXT):
    return Toolbox(FakeRepository(), context, today=TODAY)


def _clock(*values):
    ticks = iter(values)
    return lambda: next(ticks)


VAT_THEN_ANSWER = [
    LLMReply(content=None, tool_calls=(_call("get_product_vat", {"ref": "VR-SOLAIRE-BUB-08"}),), tokens=100),
    LLMReply(content="TVA à 10 % pour ce volet.", tool_calls=(), tokens=50),
]


def test_answer_cites_sources_from_tool_results():
    llm = ScriptedLLM(VAT_THEN_ANSWER)

    answer = answer_question("TVA du volet solaire ?", llm, _tools(), clock=_clock(0.0, 1.5))

    assert answer.text == "TVA à 10 % pour ce volet."
    assert [(s.kind, s.ref) for s in answer.sources] == [("regle_tva", "TVA-RENO-STD-05")]
    assert answer.grounded is True
    assert any("attestation" in warning.lower() for warning in answer.warnings)
    assert [(t.name, t.arguments) for t in answer.tool_calls] == [
        ("get_product_vat", {"ref": "VR-SOLAIRE-BUB-08"})
    ]
    assert answer.tokens == 150
    assert answer.latency_ms == 1500
    assert answer.model == "fake-model"


def test_conversation_sent_to_llm_follows_tool_calling_protocol():
    llm = ScriptedLLM(VAT_THEN_ANSWER)

    answer_question("TVA du volet solaire ?", llm, _tools(), clock=_clock(0.0, 1.0))

    first = llm.calls[0]["messages"]
    assert [m["role"] for m in first] == ["system", "user"]
    assert first[1]["content"] == "TVA du volet solaire ?"
    assert llm.calls[0]["tools"]

    second = llm.calls[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "tool"]
    assert second[2]["tool_calls"][0]["id"] == "call_1"
    assert second[3]["tool_call_id"] == "call_1"
    assert json.loads(second[3]["content"])["rule_code"] == "TVA-RENO-STD-05"


def test_answer_without_tool_call_is_not_grounded():
    llm = ScriptedLLM([LLMReply(content="Bonjour Bruno.", tool_calls=(), tokens=10)])

    answer = answer_question("Bonjour", llm, _tools(), clock=_clock(0.0, 0.1))

    assert answer.text == "Bonjour Bruno."
    assert answer.sources == ()
    assert answer.grounded is False


def test_invalid_tool_arguments_are_sent_back_to_the_llm():
    llm = ScriptedLLM(
        [
            LLMReply(content=None, tool_calls=(_call("get_product_vat", {}),), tokens=10),
            LLMReply(content="Pouvez-vous préciser le produit ?", tool_calls=(), tokens=10),
        ]
    )

    answer = answer_question("TVA ?", llm, _tools(), clock=_clock(0.0, 0.1))

    assert "error" in json.loads(llm.calls[1]["messages"][-1]["content"])
    assert answer.text == "Pouvez-vous préciser le produit ?"
    assert answer.sources == ()


def test_missing_context_stops_the_loop_and_asks_bruno():
    llm = ScriptedLLM(VAT_THEN_ANSWER)
    context = AskContext(dwelling_over_2_years=None, usage=None)

    answer = answer_question("TVA du volet solaire ?", llm, _tools(context), clock=_clock(0.0, 0.1))

    assert len(llm.calls) == 1
    assert answer.missing_context == ("dwelling_over_2_years", "usage")
    assert "2 ans" in answer.text
    assert "habitation" in answer.text
    assert answer.sources == ()


def test_loop_stops_after_max_tool_rounds():
    endless = [
        LLMReply(content=None, tool_calls=(_call("list_agreements", {}, f"call_{i}"),), tokens=1)
        for i in range(MAX_TOOL_ROUNDS + 5)
    ]
    llm = ScriptedLLM(endless)

    answer = answer_question("Accords ?", llm, _tools(), clock=_clock(0.0, 0.1))

    assert len(llm.calls) == MAX_TOOL_ROUNDS
    assert answer.text
    assert answer.grounded is False


def test_empty_llm_answer_gets_a_fallback_text():
    llm = ScriptedLLM([LLMReply(content="  ", tool_calls=(), tokens=1)])

    answer = answer_question("Question", llm, _tools(), clock=_clock(0.0, 0.1))

    assert answer.text.strip()


def test_duplicate_sources_are_listed_once():
    same_call = {"ref": "VR-SOLAIRE-BUB-08"}
    llm = ScriptedLLM(
        [
            LLMReply(
                content=None,
                tool_calls=(_call("get_product_vat", same_call, "a"), _call("get_product_vat", same_call, "b")),
                tokens=1,
            ),
            LLMReply(content="10 %.", tool_calls=(), tokens=1),
        ]
    )

    answer = answer_question("TVA ?", llm, _tools(), clock=_clock(0.0, 0.1))

    assert len(answer.sources) == 1
    assert len(answer.warnings) == len(set(answer.warnings))


@pytest.mark.parametrize("question", ["", "   ", "x" * (MAX_QUESTION_LENGTH + 1)])
def test_invalid_question_is_rejected(question):
    with pytest.raises(ValueError):
        answer_question(question, ScriptedLLM([]), _tools())


def test_llm_errors_propagate():
    class DownLLM:
        model = "down"

        def chat(self, messages, tools):
            raise LLMError("Groq indisponible")

    with pytest.raises(LLMError):
        answer_question("Question", DownLLM(), _tools())

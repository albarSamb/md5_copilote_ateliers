"""POST /api/ask with a scripted LLM and an in-memory repository (no Groq, no Neo4j)."""

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.llm.client import LLMError, LLMReply
from app.main import api, app
from app.rate_limit import AskLimits, RateLimiter
from app.routers.ask import client_key, get_ask_limits, get_llm_client
from app.routers.referentiel import get_catalog_repository
from tests.test_copilot import ScriptedLLM, _call
from tests.test_referentiel_api import DownRepository, FakeRepository

client = TestClient(app)

FULL = {"dwelling_over_2_years": True, "usage": "residential"}


def _vat_then_answer():
    return ScriptedLLM(
        [
            LLMReply(content=None, tool_calls=(_call("get_product_vat", {"ref": "VR-SOLAIRE-BUB-08"}),), tokens=100),
            LLMReply(content="TVA à 10 %.", tool_calls=(), tokens=50),
        ]
    )


def _limits(per_client=100, global_=100):
    return AskLimits(RateLimiter(per_client, 60), RateLimiter(global_, 60))


@pytest.fixture
def setup():
    def configure(llm=None, repository=None, limits=None):
        api.dependency_overrides[get_llm_client] = lambda: llm or _vat_then_answer()
        api.dependency_overrides[get_catalog_repository] = lambda: repository or FakeRepository()
        shared_limits = limits or _limits()
        api.dependency_overrides[get_ask_limits] = lambda: shared_limits

    yield configure
    api.dependency_overrides.clear()


def test_ask_returns_answer_with_sources_and_trace(setup):
    setup()

    response = client.post("/api/ask", json={"question": "TVA du volet solaire ?", "context": FULL})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "TVA à 10 %."
    assert body["sources"] == [
        {
            "kind": "regle_tva",
            "ref": "TVA-RENO-STD-05",
            "label": "Source TVA-RENO-STD-05",
            "detail": "Mention TVA-RENO-STD-05",
        }
    ]
    assert body["grounded"] is True
    assert body["missing_context"] == []
    assert body["tool_calls"] == [{"name": "get_product_vat", "arguments": {"ref": "VR-SOLAIRE-BUB-08"}}]
    assert body["model"] == "fake-model"
    assert body["tokens"] == 150
    assert any("attestation" in w.lower() for w in body["warnings"])


def test_ask_uses_request_context_for_vat(setup):
    setup()

    response = client.post(
        "/api/ask",
        json={"question": "TVA ?", "context": {"dwelling_over_2_years": False, "usage": "residential"}},
    )

    assert [s["ref"] for s in response.json()["sources"]] == ["TVA-NEUF-AGENC-06"]


def test_ask_without_context_asks_for_it(setup):
    setup()

    response = client.post("/api/ask", json={"question": "TVA du volet solaire ?"})

    assert response.status_code == 200
    assert response.json()["missing_context"] == ["dwelling_over_2_years", "usage"]
    assert response.json()["sources"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 501},
        {"question": "TVA ?", "context": {"usage": "hangar"}},
        {},
    ],
)
def test_ask_rejects_invalid_input(setup, payload):
    setup()

    response = client.post("/api/ask", json=payload)

    assert response.status_code == 422


def test_ask_llm_failure_is_503(setup):
    class DownLLM:
        model = "down"

        def chat(self, messages, tools):
            raise LLMError("Groq indisponible")

    setup(llm=DownLLM())

    response = client.post("/api/ask", json={"question": "Bonjour"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Copilote indisponible (LLM)"}


def test_ask_graph_failure_is_503(setup):
    setup(repository=DownRepository())

    response = client.post("/api/ask", json={"question": "TVA ?", "context": FULL})

    assert response.status_code == 503
    assert response.json() == {"detail": "Neo4j indisponible"}


def test_ask_is_rate_limited(setup):
    setup(limits=_limits(per_client=1))
    client.post("/api/ask", json={"question": "Bonjour", "context": FULL})

    response = client.post("/api/ask", json={"question": "Bonjour", "context": FULL})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def _request(headers, host="10.0.0.1"):
    scope = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (host, 1234),
    }
    return Request(scope)


def test_client_key_uses_last_forwarded_hop():
    request = _request({"X-Forwarded-For": "6.6.6.6, 203.0.113.7"})

    assert client_key(request) == "203.0.113.7"


def test_client_key_falls_back_to_peer_address():
    assert client_key(_request({})) == "10.0.0.1"

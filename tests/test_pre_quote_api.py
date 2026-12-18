"""Pre-quote reading and routes (step 11): fake LLM, fake graph, in-memory SQLite. No network."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.agent import note_reader
from app.agent.note_reader import MAX_NOTE_CHARS, NoteReadError, load_referential, parse_note_answer, read_note
from app.domain.pre_quote import NO_LIFT, DraftLine, QuoteContext
from app.llm.client import LLMError, LLMReply
from app.main import api, app
from app.pre_quote_store import SqlPreQuoteStore
from app.rate_limit import AskLimits, RateLimiter
from app.routers import pre_devis as pre_quote_router
from app.routers.ask import get_ask_limits, get_llm_client
from app.routers.pre_devis import get_pre_quote_store
from app.routers.referentiel import get_catalog_repository
from eval.time_pre_quotes import note_text

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite\\+pysqlite does \\*not\\* support Decimal")

client = TestClient(app)

PRODUCT_RECORDS = [
    {"ref": "PVC-FEN-CONF-04", "category": "Fenêtres PVC", "supplier": "Deceuninck", "designation": "Fenêtre PVC 2v",
     "dimensions": "125 x 120 cm", "purchase_price_ht": 290.0, "margin_coef": 1.5, "base_sale_price_ht": 435.0,
     "install_hours": 2.0, "hourly_rate_ht": 55.0, "perf_value": 1.15, "perf_indicator": "Uw", "source": None},
    {"ref": "VR-ELEC-SOMFY-09", "category": "Volets Roulants", "supplier": "Somfy / Bubendorff",
     "designation": "Volet roulant motorisé", "dimensions": None, "purchase_price_ht": 490.0, "margin_coef": 1.45,
     "base_sale_price_ht": 710.5, "install_hours": 2.0, "hourly_rate_ht": 55.0, "perf_value": 0.25,
     "perf_indicator": "DeltaR", "source": None},
]
SURCHARGE_RECORDS = [{"code": NO_LIFT, "label": "Étage", "condition": None, "install_time_pct": 15.0,
                      "mention": None, "source": None}]
AGREEMENT_RECORDS = [{"supplier": "Deceuninck", "active": True, "discount_pct": 5.0, "end_date": date(2099, 12, 31)}]

ANSWER = json.dumps({
    "client": "Gaudin",
    "ouvrages": [{"description": "fenêtre 2v pvc", "ref": "pvc-fen-conf-04", "quantite": 2},
                 {"description": "volets", "ref": "VR-ELEC-SOMFY-09", "quantite": None}],
    "contexte": {"logement_plus_2_ans": True, "usage": "habitation", "etage_sans_ascenseur": None,
                 "depose_totale": False, "hyper_centre": None},
    "a_confirmer": ["nombre de volets ?", "  "],
})


class FakeCatalog:
    def __init__(self, error=None):
        self._error = error

    def search_products(self, query, limit):
        if self._error:
            raise self._error
        return [dict(r) for r in PRODUCT_RECORDS]

    def list_surcharges(self):
        return [dict(r) for r in SURCHARGE_RECORDS]

    def list_agreements(self):
        return [dict(r) for r in AGREEMENT_RECORDS]


class FakeLLM:
    model = "fake-model"

    def __init__(self, *contents, error=None):
        self._contents = list(contents)
        self._error = error
        self.calls = []

    def chat(self, messages, tools):
        self.calls.append(messages)
        if self._error:
            raise self._error
        return LLMReply(content=self._contents.pop(0), tool_calls=(), tokens=10)


# ---------- Reading the note ----------

def test_parse_note_answer_builds_the_draft():
    draft = parse_note_answer(f"```json\n{ANSWER}\n```")

    assert draft.client == "Gaudin"
    assert draft.lines == (DraftLine("fenêtre 2v pvc", "PVC-FEN-CONF-04", Decimal("2")),
                           DraftLine("volets", "VR-ELEC-SOMFY-09", None))
    assert draft.context == QuoteContext(True, "residential", floor_without_lift=False, full_removal=False,
                                         city_centre=False)
    assert draft.questions == ("nombre de volets ?",)


def test_parse_note_answer_maps_professional_usage_and_missing_fields():
    draft = parse_note_answer('{"contexte": {"usage": "professionnel"}}')

    assert draft.lines == ()
    assert draft.client is None
    assert draft.context.usage == "professional"
    assert draft.context.dwelling_over_2_years is None


@pytest.mark.parametrize("content", [None, "", "Je ne sais pas.", "{pas du json}",
                                     '{"contexte": {"usage": "commerce"}}', '{"ouvrages": [{"ref": "X"}]}'])
def test_parse_note_answer_refuses_unusable_answers(content):
    with pytest.raises(NoteReadError):
        parse_note_answer(content)


def test_read_note_sends_the_catalog_and_retries_once():
    products, _, _ = load_referential(FakeCatalog())
    llm = FakeLLM("", ANSWER)

    draft = read_note("  visite Gaudin  ", llm, products)

    assert draft.client == "Gaudin"
    assert len(llm.calls) == 2
    system, user = llm.calls[0]
    assert "PVC-FEN-CONF-04 | Fenêtres PVC | Deceuninck" in system["content"]
    assert user["content"] == "visite Gaudin"


def test_read_note_gives_up_after_two_unusable_answers():
    with pytest.raises(NoteReadError):
        read_note("note", FakeLLM("", "rien"), [])


@pytest.mark.parametrize("note", ["   ", "x" * (MAX_NOTE_CHARS + 1)])
def test_read_note_refuses_empty_or_too_long_notes(note):
    with pytest.raises(ValueError):
        read_note(note, FakeLLM(ANSWER), [])


def test_load_referential_converts_graph_records():
    products, surcharges, agreements = load_referential(FakeCatalog())

    assert [p.ref for p in products] == ["PVC-FEN-CONF-04", "VR-ELEC-SOMFY-09"]
    assert products[0].base_sale_price_ht == Decimal("435.0")
    assert surcharges[0].install_time_pct == Decimal("15.0")
    assert agreements[0].discount_pct == Decimal("5.0")


def test_note_text_drops_the_fictive_banner(tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("[DONNÉES FICTIVES · exercice]\n\nvisite Gaudin\n", encoding="utf-8")

    assert note_text(path) == "visite Gaudin"


# ---------- Routes ----------

@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


@pytest.fixture
def use(engine):
    def _use(llm=None, catalog=None, limit=100):
        api.dependency_overrides[get_llm_client] = lambda: llm or FakeLLM(ANSWER)
        api.dependency_overrides[get_catalog_repository] = lambda: catalog or FakeCatalog()
        limits = AskLimits(RateLimiter(limit), RateLimiter(limit))  # one limiter for the whole test
        api.dependency_overrides[get_ask_limits] = lambda: limits
        api.dependency_overrides[get_pre_quote_store] = lambda: SqlPreQuoteStore(engine)
    yield _use
    api.dependency_overrides.clear()


def _create():
    return client.post("/api/pre-devis", json={"note": "visite Gaudin, 2 fenêtres pvc, des volets"})


def test_create_reads_prices_and_stores_a_draft(use):
    use()

    response = _create()

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "brouillon"
    assert body["client"] == "Gaudin"
    assert body["model"] == "fake-model"
    assert body["input"]["questions"] == ["nombre de volets ?"]
    pricing = body["pricing"]
    assert pricing["lines"][0]["total_ht"] == 1090.0  # 2 x (435 + 2 h x 55)
    assert pricing["lines"][1]["total_ht"] is None
    assert pricing["total_ht"] == 1090.0
    assert pricing["complete"] is False
    assert "ligne 2 : quantité absente" in pricing["warnings"]
    assert client.get(f"/api/pre-devis/{body['id']}").json() == body


def test_correction_is_priced_again_without_the_llm(use):
    llm = FakeLLM(ANSWER)
    use(llm=llm)
    quote = _create().json()
    corrected = quote["input"] | {"lines": [{"description": "volets", "ref": "VR-ELEC-SOMFY-09", "quantity": 3}]}
    corrected["context"] = corrected["context"] | {"floor_without_lift": True}

    response = client.put(f"/api/pre-devis/{quote['id']}", json=corrected)

    assert response.status_code == 200
    pricing = response.json()["pricing"]
    assert pricing["lines"][0]["install_ht"] == 126.5  # 2 h x 1,15 x 55
    assert pricing["total_ht"] == 2511.0
    assert pricing["total_ttc"] == 2649.11
    assert pricing["complete"] is True
    assert len(llm.calls) == 1


def test_validation_freezes_a_complete_draft(use):
    use()
    quote = _create().json()
    complete = quote["input"] | {"lines": [{"description": "fenêtres", "ref": "PVC-FEN-CONF-04", "quantity": 2}]}
    client.put(f"/api/pre-devis/{quote['id']}", json=complete)

    response = client.post(f"/api/pre-devis/{quote['id']}/valider")

    assert response.status_code == 200
    assert response.json()["status"] == "valide"
    assert response.json()["validated_at"] is not None
    assert client.put(f"/api/pre-devis/{quote['id']}", json=complete).status_code == 409
    assert client.post(f"/api/pre-devis/{quote['id']}/valider").status_code == 409
    listed = client.get("/api/pre-devis").json()
    assert [(q["id"], q["status"], q["complete"], q["total_ht"]) for q in listed] == [
        (quote["id"], "valide", True, 1090.0)]


def test_incomplete_draft_cannot_be_validated(use):
    use()
    quote = _create().json()

    response = client.post(f"/api/pre-devis/{quote['id']}/valider")

    assert response.status_code == 422
    assert "incomplète" in response.json()["detail"]


def test_unknown_pre_quote_gives_404(use):
    use()

    assert client.get("/api/pre-devis/999").status_code == 404
    assert client.post("/api/pre-devis/999/valider").status_code == 404


@pytest.mark.parametrize("payload", [{"note": ""}, {"note": "x" * 3001}, {}])
def test_invalid_note_is_refused(use, payload):
    use()

    assert client.post("/api/pre-devis", json=payload).status_code == 422


def test_unusable_model_answer_gives_502(use):
    use(llm=FakeLLM("rien", "toujours rien"))

    response = _create()

    assert response.status_code == 502
    assert client.get("/api/pre-devis").json() == []


def test_llm_failure_gives_503(use):
    use(llm=FakeLLM(error=LLMError("quota")))

    assert _create().json() == {"detail": "Copilote indisponible (LLM)"}


def test_graph_failure_gives_503(use):
    from neo4j.exceptions import ServiceUnavailable

    use(catalog=FakeCatalog(error=ServiceUnavailable("down")))

    assert _create().status_code == 503


def test_rate_limit_gives_429(use):
    use(limit=1)

    assert _create().status_code == 201
    assert _create().status_code == 429


def test_no_database_configured_gives_503(monkeypatch):
    monkeypatch.setattr(pre_quote_router, "get_engine", lambda: None)

    assert client.get("/api/pre-devis").status_code == 503


def test_note_reader_module_has_no_pricing():
    # The LLM side must never compute amounts: no price arithmetic in the reader.
    source = Path(note_reader.__file__).read_text(encoding="utf-8")
    assert "price_pre_quote" not in source


def test_rewrite_report_drops_note_text_and_keeps_results(tmp_path):
    from eval.time_pre_quotes import rewrite_report

    row = {"note": "note_01", "text": "texte brut", "seconds": 2.0,
           "input": {"client": "Gaudin", "context": {"dwelling_over_2_years": True, "usage": "residential"},
                     "lines": [], "questions": []},
           "pricing": {"lines": [], "surcharges": [], "total_ht": 0.0, "total_ttc": None, "warnings": []}}
    (tmp_path / "pre_devis_notes.json").write_text(
        json.dumps({"date": "2026-12-18", "model": "fake", "notes": [row]}), encoding="utf-8")

    rewrite_report(tmp_path)

    saved = json.loads((tmp_path / "pre_devis_notes.json").read_text(encoding="utf-8"))
    assert "text" not in saved["notes"][0]
    report = (tmp_path / "pre_devis_notes.md").read_text(encoding="utf-8")
    assert "| note_01 | Gaudin |" in report
    assert "texte brut" not in report

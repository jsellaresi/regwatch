import importlib
import types

import fitz
import pytest
from fastapi.testclient import TestClient

from regwatch.platform import config
from regwatch.document_intake import store as document_store
from regwatch.api import main
from regwatch.shared.errors import PipelineError

extract_mod = importlib.import_module("regwatch.document_intake.extraction")
guard_mod = importlib.import_module("regwatch.graph.nodes.guardrails")
judge_mod = importlib.import_module("regwatch.graph.nodes.agent_judge")
retrieve_mod = importlib.import_module("regwatch.graph.nodes.retrieve_regulations")
rerank_mod = importlib.import_module("regwatch.graph.nodes.rerank")


class _Boom:
    def invoke(self, *_a, **_k):
        raise ConnectionError("down")


def _blank_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page()
    return doc.tobytes()


@pytest.fixture(autouse=True)
def no_langfuse(monkeypatch):
    monkeypatch.setattr(extract_mod, "get_langfuse", lambda: types.SimpleNamespace(get_trace_url=lambda: ""))


def test_extract_says_to_upload_again_when_the_document_is_gone():
    with pytest.raises(PipelineError, match="súbelo de nuevo"):
        extract_mod.multimodal_extract({"doc_hash": "0" * 64, "document_name": "p.pdf"})


def test_extract_names_the_scanned_page_when_vision_fails(monkeypatch):
    doc_hash = document_store.put(_blank_pdf())
    monkeypatch.setattr(extract_mod, "_get_llm_vision", lambda: _Boom())
    with pytest.raises(PipelineError, match="página escaneada 1"):
        extract_mod.multimodal_extract({"doc_hash": doc_hash, "document_name": "p.pdf"})


def _guard(monkeypatch, llm):
    monkeypatch.setattr(guard_mod, "_get_llm_guard", lambda: llm)
    return guard_mod.input_guardrail({"extracted_text": "Política de retención.", "document_name": "p.pdf"})


def test_input_guardrail_fails_loudly_when_the_llm_check_cannot_run(monkeypatch):
    with pytest.raises(PipelineError, match="comprobación de seguridad"):
        _guard(monkeypatch, _Boom())


@pytest.mark.parametrize("verdict", ["SAFE", "**SAFE**", "safe."])
def test_input_guardrail_passes_a_safe_verdict(monkeypatch, verdict):
    llm = types.SimpleNamespace(invoke=lambda _p: types.SimpleNamespace(content=verdict))
    assert _guard(monkeypatch, llm)["guardrail_passed"] is True


@pytest.mark.parametrize("verdict", ["BLOCKED: inyección", "No puedo ayudar con eso.", ""])
def test_input_guardrail_blocks_anything_that_is_not_a_safe_verdict(monkeypatch, verdict):
    llm = types.SimpleNamespace(invoke=lambda _p: types.SimpleNamespace(content=verdict))
    assert _guard(monkeypatch, llm)["guardrail_passed"] is False


def test_judge_failure_is_a_pipeline_error(monkeypatch):
    monkeypatch.setattr(judge_mod, "_get_llm_judge", lambda: _Boom())
    state = {"gap_report": {"gaps": []}, "extracted_text": "x", "retrieved_regulations": []}
    with pytest.raises(PipelineError, match="judge"):
        judge_mod.agent_judge(state)


def test_retrieval_failure_points_at_the_database_and_the_corpus(monkeypatch):
    monkeypatch.setattr(retrieve_mod, "get_hybrid_retriever", lambda: _Boom())
    with pytest.raises(PipelineError, match="corpus ingestado"):
        retrieve_mod.retrieve_regulations({"extracted_text": "Política de retención."})


def test_rerank_falls_back_to_the_local_model_when_cohere_fails_for_any_reason(monkeypatch):
    monkeypatch.setattr(rerank_mod, "COHERE_API_KEY", "key")
    monkeypatch.setattr(rerank_mod, "_get_cohere", lambda: types.SimpleNamespace(
        compress_documents=lambda **_k: (_ for _ in ()).throw(TimeoutError("slow"))))
    monkeypatch.setattr(rerank_mod, "_get_local_ce", lambda: types.SimpleNamespace(
        predict=lambda pairs: [float(i) for i, _ in enumerate(pairs)]))
    regs = [{"content": "a", "regulation": "GDPR"}, {"content": "b", "regulation": "GDPR"}]
    out = rerank_mod.rerank({"extracted_text": "q", "retrieved_regulations": regs})
    assert [r["content"] for r in out["retrieved_regulations"]] == ["b", "a"]


def test_api_returns_the_pipeline_error_message_with_502(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "k")
    graph = types.SimpleNamespace(ainvoke=lambda *_a, **_k: _raise(PipelineError("Falló el paso X.")))
    monkeypatch.setattr(main, "get_graph", lambda: graph)
    resp = TestClient(main.app).post(
        "/analyze", headers={"X-API-Key": "k"}, data={"policy_id": "p"},
        files={"file": ("p.pdf", b"%PDF-1.7 body", "application/pdf")})
    assert resp.status_code == 502
    assert resp.json() == {"status": "error", "error": "Falló el paso X."}


async def _raise(exc):
    raise exc

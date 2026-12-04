from langchain_core.messages import AIMessage

import regwatch.graph.nodes.guardrails as guardrails


def test_guard_model_has_thinking_disabled(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(guardrails, "_llm_guard", None)
    llm = guardrails._get_llm_guard()
    assert llm.thinking == {"type": "disabled"}
    monkeypatch.setattr(guardrails, "_llm_guard", None)


def test_thinking_only_reply_blocks_with_a_reason(monkeypatch):
    reply = AIMessage(content=[{"type": "thinking", "thinking": "...", "signature": "x"}])
    monkeypatch.setattr(guardrails, "_invoke_guard", lambda text: reply)
    result = guardrails.input_guardrail({"extracted_text": "Política de retención de datos.", "document_name": "p.pdf"})
    assert result["guardrail_passed"] is False
    assert result["guardrail_reason"]

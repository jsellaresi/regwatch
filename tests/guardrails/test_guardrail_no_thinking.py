from langchain_core.messages import AIMessage

import regwatch.guardrails.checks as guardrails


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


def test_guard_prompt_tells_the_model_redaction_placeholders_are_not_a_reason_to_block(monkeypatch):
    sent = []
    fake = type("Fake", (), {"invoke": lambda self, prompt: (sent.append(prompt), AIMessage(content="SAFE"))[1]})()
    monkeypatch.setattr(guardrails, "_get_llm_guard", lambda: fake)
    result = guardrails.input_guardrail({"extracted_text": "Cliente con DNI 12345678Z.", "document_name": "p.pdf"})
    assert result["guardrail_passed"] is True and result["extracted_text"] == "Cliente con DNI [DNI]."
    assert "[DNI]" in sent[0] and "no es motivo de bloqueo" in sent[0] and "12345678Z" not in sent[0]

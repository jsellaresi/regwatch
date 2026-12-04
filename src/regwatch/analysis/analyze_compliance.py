import logging

from langchain_anthropic import ChatAnthropic
from regwatch.platform.config import MODEL_ANALYZER, REG_CONTEXT_CHARS
from langchain_core.messages import SystemMessage, HumanMessage
from langfuse import observe
from regwatch.shared.state import RegWatchState
from regwatch.analysis.schemas import GapReport
from regwatch.platform.config import get_langfuse, langfuse_configured
from regwatch.analysis.prompts import ANALYZER_PROMPT

logger = logging.getLogger(__name__)

LOCAL_PROMPT_VERSION = "local"

_analyzer = None


def _get_analyzer():
    global _analyzer
    if _analyzer is None:
        _analyzer = ChatAnthropic(model=MODEL_ANALYZER).with_structured_output(GapReport)
    return _analyzer


def _get_versioned_prompt() -> tuple[str, str]:
    if langfuse_configured():
        try:
            prompt_obj = get_langfuse().get_prompt("compliance-analyzer", label="production")
            return prompt_obj.prompt, str(prompt_obj.version)
        except Exception as e:
            logger.warning("Langfuse prompt unavailable (%s); using the local prompt", type(e).__name__)
    return ANALYZER_PROMPT, LOCAL_PROMPT_VERSION


def build_retry_feedback(state: RegWatchState) -> str:
    """Render the previous attempt's guardrail/judge feedback as a prompt
    block, or "" if this is a fresh (non-retry) run. Without this, a retry
    resends the exact same prompt — with the global LLM cache enabled
    (config.init_llm_cache) that's a cache hit on the same failing
    response, so the retry loop can never actually correct anything. Pure/side-effect-free so it can be unit tested directly."""
    lines = []
    guardrail_reason = state.get("guardrail_reason")
    if guardrail_reason:
        lines.append(f"- Guardrail de salida: {guardrail_reason}")
    judge_scores = state.get("judge_scores") or {}
    critical_issues = judge_scores.get("critical_issues") or []
    lines.extend(f"- Judge: {issue}" for issue in critical_issues)
    if judge_scores and not judge_scores.get("approved", True) and not critical_issues:
        lines.append(f"- Judge: puntuación global {judge_scores.get('overall_score', 0):.1f}/10 en el intento "
                     f"{state.get('judge_attempt', 0)}, por debajo del umbral; "
                     "mejora la precisión legal, las citas y las remediaciones")
    if state.get("human_decision") == "reject":
        lines.append(f"- Revisor humano: rechazó el informe del intento {state.get('judge_attempt', 0)}; "
                     "revisa los gaps y su justificación")
    if not lines:
        return ""
    return "## Correcciones requeridas del intento anterior\n" + "\n".join(lines) + "\n\n"


def build_analyzer_messages(system_prompt: str, extracted_text: str, retrieved_regulations: list[dict],
                            tool_results: list[dict], retry_feedback: str = "") -> list:
    """The exact messages sent to the analyzer; shared with the eval gate so it scores the production input."""
    reg_context = "\n\n".join(f"[{r['regulation']}]\n{r['content']}" for r in retrieved_regulations)
    tool_context = "\n".join(t.get("result", "") for t in tool_results)
    return [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"{retry_feedback}"
            f"## Documento a analizar\n{extracted_text[:6000]}\n\n"
            f"## Regulaciones relevantes recuperadas\n{reg_context[:REG_CONTEXT_CHARS]}\n\n"
            f"## Información adicional de herramientas\n{tool_context[:1000]}\n\n"
            "Genera el informe de compliance."
        )),
    ]


@observe(name="analyze_compliance")
def analyze_compliance(state: RegWatchState) -> dict:
    try:
        system_prompt, prompt_version = _get_versioned_prompt()
        logger.info("analyze_compliance: prompt_version=%s", prompt_version)
        retry_feedback = build_retry_feedback(state)
        if retry_feedback:
            logger.info("analyze_compliance: retrying with feedback from previous attempt")

        msgs = build_analyzer_messages(system_prompt, state["extracted_text"], state["retrieved_regulations"],
                                       state.get("tool_results", []), retry_feedback)
        report: GapReport = _get_analyzer().invoke(msgs)
        logger.info("analyze_compliance: %d gaps identified", len(report.gaps))
        return {"gap_report": report.model_dump(), "prompt_version": prompt_version, "error": ""}
    except Exception as e:
        logger.error("analyze_compliance error: %s", type(e).__name__, exc_info=True)
        return {"error": f"analyze_compliance: {e}"}

from regwatch.graph.nodes.guardrails import output_guardrail, route_after_output_guardrail


def _state(refs, attempt=0):
    return {"gap_report": {"gaps": [{"regulation_ref": r} for r in refs]}, "output_guardrail_attempt": attempt}


def test_reports_every_invalid_citation_in_one_pass():
    result = output_guardrail(_state(["GDPR Art. 5(1)e", "GDPR Art. 6(1)(a)", "MiFID Art 9"]))
    assert result["guardrail_passed"] is False
    assert "'GDPR Art. 5(1)e'" in result["guardrail_reason"]
    assert "'MiFID Art 9'" in result["guardrail_reason"]
    assert "GDPR Art. 6(1)(a)" not in result["guardrail_reason"]
    assert result["output_guardrail_attempt"] == 1


def test_passing_resets_the_attempt_counter():
    result = output_guardrail(_state(["GDPR Art. 17(1)"], attempt=2))
    assert result["guardrail_passed"] is True
    assert result["output_guardrail_attempt"] == 0


def test_retries_are_capped_before_human_review():
    failing = {"guardrail_passed": False, "output_guardrail_attempt": 1}
    assert route_after_output_guardrail(failing) == "analyze_compliance"
    assert route_after_output_guardrail({**failing, "output_guardrail_attempt": 2}) == "human_review_checkpoint"

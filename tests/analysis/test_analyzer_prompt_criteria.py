from regwatch.analysis.prompts import ANALYZER_PROMPT


def test_prompt_states_when_a_gap_exists_and_renders_the_empty_report_literally():
    assert "## Criterios para decidir si hay un gap" in ANALYZER_PROMPT
    assert "NO una lista de comprobación" in ANALYZER_PROMPT
    assert '{"gaps": []}' in ANALYZER_PROMPT and "{{" not in ANALYZER_PROMPT

# AGENTS.md

## Project

RegWatch: agentic compliance gap analysis of internal policy PDFs against EU financial regulations (LangGraph, hybrid RAG, guardrails, HITL, eval gate). Architecture and decisions: `README.md`, `docs/` (ADRs, RUNBOOK).

## Behavior rules

1. Ask before assuming. Surface the ambiguity explicitly.
2. Write the minimum code that solves the actual problem. No abstraction layers for single-use code.
3. Only touch files and functions directly related to the task. If something adjacent looks wrong, flag it; don't silently fix it.
4. Say "I'm not sure" when you're not sure. Don't invent.

## Workflow

- Every change goes through a pull request to `main`; never push to `main` and never stack PRs.
- Add a test alongside a fix whenever one can meaningfully guard it. Run `PYTHON_DOTENV_DISABLED=1 uv run pytest tests -q` (the local `.env` otherwise leaks into the subprocess tests).
- Docs, code and comments in English; the product (prompts, UI, guardrail messages, corpus) stays Spanish.
- Keep code comments to one short line; put rationale in the PR description.
- Use only synthetic documents (`fixtures/`); never real policies or personal data.

## Secrets

`.env` holds API keys and is git-ignored. Do not commit it, echo its values or copy it into new files.

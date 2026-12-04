# ADR-0015: Package structure by product capability

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Since ADR-0001 the code is organized by technology: `graph/` (the LangGraph engine, with every node in `graph/nodes/`), `api/` (FastAPI), `tools/` and a handful of loose infrastructure modules. Opening `src/regwatch/` says "LangGraph and FastAPI", not what the product does. The 13 nodes of the pipeline belong to different concerns (ingesting regulations, reading a document, guarding input, retrieving, analyzing, human review, reporting, memory, caching) that only appear together in the graph wiring.

## Decision

Group `src/regwatch/` by **product capability**; the technology is an implementation detail inside each one.

| Package | Responsibility |
|---|---|
| `ingestion/` | Load the regulation corpus into pgvector, tag articles |
| `document_intake/` | Turn an uploaded PDF into text (digital pages and Vision), transient document store |
| `guardrails/` | Input and output guardrails, prompt-injection detection |
| `retrieval/` | Hybrid retriever, query decomposition, rerank, enrichment sub-agent, EUR-Lex and web-search tools |
| `analysis/` | Gap analysis, analyzer prompt, schemas (`Gap`, `GapReport`, `JudgeScores`), agent-as-judge |
| `review/` | Human-in-the-loop checkpoint and interrupt payload |
| `reporting/` | Report formatting, JIRA tickets |
| `memory/` | Episodic memory and the per-policy gap diff |
| `caching/` | Analysis cache and its invalidation |
| `pipeline/` | The LangGraph wiring (`builder.py`) that composes the capabilities |
| `api/` | The HTTP layer only |
| `shared/` | What several capabilities need: `state.py` (`RegWatchState`), `errors.py` (`PipelineError`), `llm_text.py` |
| `platform/` | Infrastructure: `config.py`, `db.py`, `observability/` |

`caching/` and `memory/` stay separate: one avoids repeating an identical analysis, the other tracks how a policy's gaps evolve.

**Dependency rules**
- A capability depends on `shared/` and `platform/`, and on another capability only through that capability's public API (its package `__init__`), without cycles.
- `pipeline/` and `api/` compose capabilities; no capability imports them.
- `shared/` and `platform/` import no capability.

The state lives in `shared/state.py`, not in `pipeline/`, so the 13 nodes do not depend on the orchestration that wires them. `tools/regulation_tools.py` is split: EUR-Lex and web search go to `retrieval/`, the JIRA tool to `reporting/`.

## Consequences

**Positive**
- The top level states what the product does; each capability can be read, tested and changed on its own.
- The dependency rules can be checked by an architecture test.
- Tests mirror the same packages (`tests/<capability>/`).

**Negative / trade-offs**
- Two cross-capability dependencies exist today and are allowed through public APIs: `reporting` uses `memory` (`gap_key`, `diff_with_memory`) and `ingestion` uses `caching` (invalidation after re-ingestion).
- LangGraph nodes are spread across packages, so the full graph is only visible in `pipeline/builder.py`.
- Moving the code changes every import path and the code paths cited in the ADRs, README and RUNBOOK.

## Alternatives considered

- **Keep `graph/`, `api/`, `tools/`:** rejected; it names the frameworks, not the product.
- **One package per graph node:** rejected; 13 packages of one file each, with no cohesion between related nodes (`retrieve_regulations` and `rerank`).
- **State in `pipeline/`:** rejected; every capability would import the orchestration layer and create cycles with `builder.py`.
- **Merge `caching/` and `memory/` into `persistence/`:** rejected; it names the storage mechanism, not the capability.

## References

- Code: `src/regwatch/`.
- Builds on ADR-0001 (LangGraph orchestrator).

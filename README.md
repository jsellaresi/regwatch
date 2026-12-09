# RegWatch — Agentic Compliance Analysis for European Financial Regulations

Upload an internal policy PDF and get a structured gap report against GDPR, MiFID II and the AML directives: exact article citations, a risk level and a remediation step per gap, and optional JIRA tickets. Built with LangGraph, hybrid RAG (pgvector + BM25, cross-encoder reranking), two-layer guardrails, a cross-model agent-as-judge, human-in-the-loop review and a CI evaluation gate that decides whether a prompt reaches production. Every design decision is recorded as an ADR.

Use only synthetic documents — do not upload real policies or personal data to the external LLM services.

**Not legal advice.** RegWatch is a portfolio project: its output is a draft for a human reviewer, the regulation corpus is a snapshot of EU texts, and the evaluation labels have not been reviewed by a lawyer.

**Language:** the documentation and code are in English, but the product itself works in Spanish — the regulation corpus (EU texts in Spanish), the analysis prompts, the guardrail and error messages and the UI are Spanish by design.

## Quick Start

```bash
git clone https://github.com/jsellaresi/regwatch.git
cd regwatch
cp .env.example .env          # fill in ANTHROPIC_API_KEY, OPENAI_API_KEY, REGWATCH_API_KEY (LANGFUSE_* is optional)

docker compose up -d --build

# Seed the RAG corpus (first time only)
docker compose exec api python -m scripts.ingest_regulations
# Only with Langfuse configured: register the analyzer prompt there
# docker compose exec api python -m scripts.register_prompts

# Generate the synthetic test policies and copy them to ./fixtures
docker compose exec api python -m scripts.make_fixtures --out /tmp/fixtures
docker compose cp api:/tmp/fixtures ./fixtures
```

Prerequisites: Docker with Compose v2, an Anthropic and an OpenAI API key. [Langfuse](https://langfuse.com) is optional: without it the analyzer uses the prompt bundled in `src/regwatch/analysis/prompts.py` (reported as `prompt_version: "local"`) and nothing is traced; with it, the prompt is versioned there and the eval gate can promote it. `REGWATCH_API_KEY` is any secret you choose: the API refuses to start without it and the UI asks for it on load. Without `COHERE_API_KEY` the first analysis downloads a local reranker (about 2 GB) into the `hf_cache` volume, so it is slow once. The local reranker runs on CPU, so a new document can take a few minutes to rerank; with `COHERE_API_KEY` that step is much faster.

Open the UI, upload `fixtures/policy_retencion.pdf` and follow the pipeline.

| Service | URL |
|---|---|
| Frontend (UI) | http://localhost:5173 |
| API (Swagger) | http://localhost:8000/docs |
| PostgreSQL | localhost:5432 (`regwatch` / `POSTGRES_PASSWORD`, default `regwatch`) |

All ports are bound to `127.0.0.1`, so the stack is not reachable from other machines.

For full setup instructions, local development without Docker, and how to test all pipeline paths → **[RUNBOOK.md](docs/RUNBOOK.md)**

---

## Screenshots

Captured from the running Docker stack with the synthetic fixtures in `fixtures/` (see `scripts/make_fixtures.py`). The UI is in Spanish by design.

**Demo** — `policy_pii.pdf` goes through the pipeline and pauses for human review; the analyst approves the report:

![Screen recording of policy_pii.pdf running through the pipeline and being approved in the human review panel](docs/images/demo-pii-review.gif)

**Gap report** — all 13 pipeline steps completed for `policy_retencion.pdf`:

![Pipeline rail with all 13 steps completed and the gap report summary for policy_retencion.pdf](docs/images/report-pipeline.jpg)

**Gaps with citations, risk and remediation** — each gap points to the exact GDPR article:

![Gap table listing each GDPR article cited, its risk level and the remediation step](docs/images/gaps-table.jpg)

**Human-in-the-loop** — the graph pauses after the judge and waits for approval before creating tickets:

![Human review panel where the analyst approves or rejects the report before tickets are created](docs/images/human-review.jpg)

**Input guardrail** — `policy_injection.pdf` is blocked before retrieval and no report is generated:

![Input guardrail blocking policy_injection.pdf before retrieval, with no report generated](docs/images/guardrail-blocked.jpg)

---

## Architecture

```
PDF Upload → check_cache ──hit──► cache_hit_end
                 │ miss
          multimodal_extract → input_guardrail ──blocked──► blocked_end
                                      │ fan-out
              retrieve_regulations ───┤
                  rerank              │
              enrich_agent ⇄ tools_node
              collect_tool_results ───┘ join
                              analyze_compliance
                              output_guardrail
                              agent_judge
                              human_review_checkpoint (HITL) ──rejected──► analyze_compliance
                                      │ approved            └─ error ─────► error_end
                              format_report → write_cache → create_tickets → store_episodic_memory
```

The UI shows these as 13 steps (Cache, Extracción, Guardrail entrada, Retrieval, Reranking, Tools, Análisis, Guardrail salida, Judge, Revisión humana, Informe, Tickets JIRA, Memoria). A run that is not served from the cache or blocked by the input guardrail passes through human review: the judge only decides whether the analysis is retried first.

**LangGraph** orchestrates the pipeline. **LangFuse** traces every node. **Vue 3** streams live node progress via SSE.

## Project Structure

```
regwatch/
├── src/regwatch/                # the installable package, one folder per capability (ADR-0015)
│   ├── ingestion/               # load the PDF corpus into pgvector (CLI: scripts/ingest_regulations.py)
│   ├── document_intake/         # extraction.py (digital pages + Vision), store.py (transient PDF bytes keyed by sha256)
│   ├── guardrails/              # checks.py: input (injection, PII, LLM check) and output (citation format) guardrails
│   ├── retrieval/               # retriever.py (hybrid pgvector + BM25), retrieve_regulations.py, rerank.py (Cohere / BGE local),
│   │                            # enrich_agent.py (LLM sub-agent + ToolNode loop), regulation_tools.py (EUR-Lex, web search)
│   ├── analysis/                # analyze_compliance.py, agent_judge.py (GPT-4o judge), schemas.py (Gap, GapReport), prompts.py
│   ├── review/                  # human_review.py (interrupt() HITL), interrupts.py (payload for the API)
│   ├── reporting/               # format_report.py, create_tickets.py (deterministic JIRA), jira.py (@tool)
│   ├── memory/                  # episodes.py: episodic gap tracking and diff
│   ├── caching/                 # cache.py (check_cache / write_cache), invalidation.py
│   │
│   ├── pipeline/                # LangGraph wiring
│   │   ├── builder.py           # StateGraph + get_graph() singleton
│   │   └── nodes.py             # the nodes, gathered from the capabilities' public APIs
│   │
│   ├── api/
│   │   ├── main.py              # FastAPI: /analyze, /analyze/stream (SSE), /resume, /state/{thread_id}, /chat, /ingest
│   │   ├── security.py          # X-API-Key check + PDF upload validation
│   │   └── chat.py              # /chat question guardrail + delimited prompt
│   │
│   ├── shared/                  # used by several capabilities
│   │   ├── state.py             # RegWatchState TypedDict
│   │   ├── errors.py            # PipelineError
│   │   ├── citations.py         # VALID_CITATION_RE
│   │   └── llm_text.py          # text of a chat model reply
│   │
│   └── platform/                # infrastructure
│       ├── config.py            # env vars, LangFuse client, LLM cache
│       ├── db.py                # async connection pool
│       └── observability/
│           └── tracing.py       # LangFuse span enrichment + score logging
│
├── frontend/
│   └── src/
│       ├── composables/useAnalysis.js
│       └── components/RegWatch.vue
│
├── scripts/                     # CLIs, run from the repo root (`python -m scripts.<name>`)
│   ├── ingest_regulations.py    # runs regwatch.ingestion
│   ├── make_fixtures.py         # synthetic test policies (fixtures/)
│   ├── register_prompts.py      # create/version prompt in LangFuse
│   └── promote_prompt.py        # staging → production
│
├── evals/
│   ├── golden_dataset.py
│   ├── eval_suite.py            # staging prompt vs the golden dataset (precision/recall)
│   ├── retrieval_eval.py        # regulation/article hit rate of retrieval + rerank
│   └── retrieval_suite.py       # retrieval gate tests (thresholds via env vars)
│
├── tests/                       # mirrors src/regwatch (one folder per capability) plus scripts/ and evals/
├── .github/workflows/           # health-check (lint + tests) and eval-gate
│
├── migrations/
│   ├── 001_cache.sql            # analysis_cache table
│   ├── 002_memory.sql           # policy_episodes table
│   └── 003_fix_llm_cache.sql    # drops the old LLM cache table (recreated hashed)
│
├── docker/
│   ├── init-db.sql              # CREATE EXTENSION vector
│   └── nginx.conf               # SPA + API proxy (SSE-safe)
│
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml               # dependencies (uv)
└── .env.example
```

## Stack

| Layer | Technology |
|---|---|
| Orchestration | LangGraph (StateGraph + PostgreSQL checkpointer + `interrupt()`) |
| Analysis LLM | `claude-haiku-5-5` |
| Judge LLM | `gpt-4o` |
| Guardrails LLM | `claude-haiku-5-5` |
| Chat LLM | `gpt-4o` |
| Vision LLM | `claude-sonnet-5-5` (multimodal, scanned PDFs) |
| Embeddings | `text-embedding-3-small` (OpenAI) |
| Vector DB | PostgreSQL + pgvector |
| Keyword search | BM25Retriever (rank_bm25) |
| Reranking | Cohere Rerank 3 (or local `BAAI/bge-reranker-v2-m3`) |
| Observability | LangFuse |
| API | FastAPI + SSE streaming |
| Frontend | Vue 3 + Vite |

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | ✅ | Analysis + Vision |
| `OPENAI_API_KEY` | ✅ | Embeddings + Judge |
| `LANGFUSE_PUBLIC_KEY` | ❌ | Observability and prompt versioning (needs both keys; the prompt falls back to `src/regwatch/analysis/prompts.py`) |
| `LANGFUSE_SECRET_KEY` | ❌ | Same as above |
| `LANGFUSE_HOST` | ❌ | LangFuse endpoint (default `https://cloud.langfuse.com`) |
| `DATABASE_URL` | ✅ | PostgreSQL connection string |
| `REGWATCH_API_KEY` | ✅ | Key every API request must send in `X-API-Key` (the UI asks for it on load); the API refuses to start without it |
| `MAX_UPLOAD_MB` | ❌ | Max uploaded PDF size (default `20`); non-PDF uploads are rejected |
| `JIRA_API_TOKEN` | ❌ | Ticket creation token (required if `JIRA_ENABLED=true`) |
| `JIRA_ENABLED` | ❌ | Set to `true` to enable JIRA ticket creation (default: `false`) |
| `JIRA_BASE_URL` | ❌ | Your Atlassian instance URL (e.g. `https://acme.atlassian.net`) |
| `JIRA_EMAIL` | ❌ | Account the token belongs to (Jira Cloud uses Basic auth `email:token`) |
| `JIRA_PROJECT_KEY` | ❌ | Project where tickets are created (e.g. `COMPL`) |
| `TAVILY_API_KEY` | ❌ | Enables the web-search enrichment tool |
| `COHERE_API_KEY` | ❌ | Reranking (falls back to local BGE if absent) |

## Testing

```bash
uv sync
uv run pytest tests -q        # no env vars, DB or network required
uv run pytest evals/eval_suite.py -q       # staging prompt vs the golden dataset (needs live API keys and the ingested corpus)
uv run pytest evals/retrieval_suite.py -q  # retrieval + rerank hit rate (needs the corpus ingested, OpenAI key, a reranker)
```

Four layers, from cheapest to most realistic:

| Layer | What it checks | Needs |
|---|---|---|
| Unit tests (`tests/`) | Regexes, routing functions, SQL strings, config, security helpers | nothing |
| Graph wiring (`tests/pipeline/test_graph_wiring.py`) | The real compiled graph with scripted fakes for LLMs, DB and Langfuse: retries, escalation to human review, blocking, cache short-circuit, PII redaction reaching the prompt | nothing |
| Live Postgres (`tests/scripts/test_live_postgres.py`, `tests/evals/test_live_retrieval.py`) | Re-ingestion, HNSW index and the hybrid retriever against a real pgvector database, with fake embeddings | `REGWATCH_TEST_DATABASE_URL` pointing at a disposable database whose name contains `test` (skipped otherwise; the health-check workflow provides one) |
| Eval gate (`evals/`) | Analyzer precision/recall and retrieval hit rate with real models | API keys, the ingested corpus |

CI runs lint and the first three layers on every push and pull request to `main` (`.github/workflows/health-check.yml`); the eval gate (`.github/workflows/eval_gate.yml`) ingests the corpus into a pgvector service, runs both eval suites and, only if they pass, promotes the staged prompt.

### CI and secrets

The eval gate calls paid LLM APIs, so it only runs for the repository owner, on `main` or manually, and reads its keys from the `evals` GitHub environment (restricted to `main`). Pull requests from forks never receive secrets, and external contributors' workflows need approval before they run.

The manual, owner-only `Register Prompt (staging)` workflow uses the same `evals` environment to register the current prompt text in Langfuse as the `staging` version that the gate evaluates.

## Evaluation results

Last local measurement of the analyzer against the golden dataset (17 synthetic cases, 3 runs, local prompt, real models):

| Metric | Result | CI gate threshold |
|---|---|---|
| Precision | 0.94 (0.941 in each run) | 0.85 |
| Recall | 0.99 | 0.80 |

Citations are scored at article level. The dataset is small and its labels are the maintainer's reading of the regulations, so treat the numbers as a regression signal, not as a measure of legal accuracy (see the limitations below). The few-shot examples in the prompt do not use any article the dataset expects, so the eval does not measure text the model was shown.

## Known limitations

- **Single shared API key.** No per-user identity or rate limiting, and any `thread_id` can be read with the key.
- **Cache hits.** A cache hit returns the stored report of an earlier run verbatim (its `policy_id` and prompt version included) and skips human review, tickets and memory; the key is the document hash alone.
- **Gap identity** is the regulation reference, so two distinct gaps on the same article count as one in the episodic memory.
- **Guardrails** rely on finite pattern lists (Spanish and English injections, DNI/NIE/IBAN/card/SSN) plus an LLM check; paraphrased attacks depend on the LLM check alone. Company tax IDs are not redacted.
- **Enrichment adds little.** The EUR-Lex amendments tool does not work: EUR-Lex answers automated requests with `202` and a WAF challenge (checked 2026-12-01), so the tool fails loudly instead of reporting "no amendments"; web search only works with `TAVILY_API_KEY`. Without it the enrichment step runs but contributes nothing to the report.
- **Uploads** are limited to PDFs up to `MAX_UPLOAD_MB`; a file with a valid header but a corrupt body fails inside extraction.
- **Uploaded PDFs live in process memory** (`src/regwatch/document_intake/store.py`) between upload and extraction, so an API restart in that window fails that run with an "upload it again" error.
- **Windows:** `psycopg` async cannot use asyncio's default `ProactorEventLoop`, so the connection pool times out. Run the stack with Docker (Linux) or WSL.
- **Evals.** The golden dataset has 17 synthetic cases (13 with an expected gap). Its legal labels have not been reviewed by a lawyer, citations are scored at article level, and the precision/recall (`0.85`/`0.80`) and retrieval (`RETRIEVAL_MIN_REGULATION_HIT`, `RETRIEVAL_MIN_ARTICLE_HIT`) thresholds are provisional until calibrated over several real runs. One case can fit more than one article (the identity-verification case fits Art. 11, 13 and 14 of the 4AMLD), so a miss can be a labelling question rather than a defect.
- **Article attribution of chunks** relies on the "Artículo N" headers found at ingestion, so a cross-reference that starts a line can be tagged with the wrong article. Recitals and annexes carry no article and are left out of the rerank.
- **The LLM-dependent paths** (analysis, vision, judge, semantic guardrail, chat) are verified only by the eval gate (which covers the analyzer prompt and retrieval, not the full pipeline end to end) and by manual runs, not by the key-less test layers. The scanned-PDF vision path has no automated check.
- **Cache invalidation on prompt promotion.** `promote_prompt` clears `analysis_cache` in whatever database `DATABASE_URL` points at; run from CI that is the job's throwaway database, so a deployment's cached reports stay stale until the 7-day TTL expires.

## License

[MIT](LICENSE)

Built as the final project of an AI Engineering master's program.

## Documentation

- **[docs/GETTING-STARTED.md](docs/GETTING-STARTED.md)** — setup, first run, how to use the UI (start here)
- **[RUNBOOK.md](docs/RUNBOOK.md)** — exhaustive testing paths, fixtures, curl examples
- **[docs/](docs/README.md)** — 15 Architecture Decision Records (the *why* behind each design choice)

| ADR | Decision |
|---|---|
| [ADR-0001](docs/ADR-0001-langgraph-orchestrator.md) | LangGraph as central orchestrator |
| [ADR-0002](docs/ADR-0002-postgres-unified-store.md) | PostgreSQL as unified store |
| [ADR-0003](docs/ADR-0003-hybrid-retrieval.md) | Hybrid retrieval: pgvector + BM25 + RRF |
| [ADR-0004](docs/ADR-0004-hnsw-vector-index.md) | HNSW vector index |
| [ADR-0005](docs/ADR-0005-cross-encoder-reranking.md) | Cross-encoder reranking |
| [ADR-0006](docs/ADR-0006-caching.md) | Caching strategy (result + LLM) |
| [ADR-0007](docs/ADR-0007-two-layer-guardrails.md) | Two-layer guardrails with retry cap |
| [ADR-0008](docs/ADR-0008-structured-output-pydantic.md) | Structured output with Pydantic |
| [ADR-0009](docs/ADR-0009-prompt-versioning-eval-gate.md) | Prompt versioning + CI eval gate |
| [ADR-0010](docs/ADR-0010-agent-as-judge.md) | Agent-as-Judge with a different model |
| [ADR-0011](docs/ADR-0011-human-in-the-loop-interrupt.md) | Human-in-the-loop with `interrupt()` |
| [ADR-0012](docs/ADR-0012-tools-pattern.md) | Tools pattern: gather with LLM, act deterministically |
| [ADR-0013](docs/ADR-0013-episodic-memory.md) | Episodic memory only (no conversational) |
| [ADR-0014](docs/ADR-0014-multimodal-vision.md) | Multimodal extraction with Claude Vision |
| [ADR-0015](docs/ADR-0015-capability-based-structure.md) | Package structure by product capability |

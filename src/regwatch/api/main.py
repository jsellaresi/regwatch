import json
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse
from langgraph.types import Command
from langchain_openai import ChatOpenAI
from regwatch.platform import config
from regwatch.platform.config import MODEL_CHAT
from regwatch.graph import get_graph, init_graph
from regwatch.shared.errors import PipelineError
from regwatch.api.chat import build_chat_messages, validate_question
from regwatch.api.interrupts import extract_interrupt_payload
from regwatch.api.security import read_pdf_upload, require_api_key
from regwatch.document_intake import store as document_store
from regwatch.retriever import refresh_hybrid_retriever
from regwatch.ingestion import ingest_regulation, REGULATIONS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.validate_required()
    if not config.API_KEY:
        raise RuntimeError("Falta REGWATCH_API_KEY: la API no arranca sin autenticación (revisa tu .env)")
    config.init_llm_cache()
    # Prompt registration/promotion is owned by the eval-gate CI pipeline
    # (ADR-0009) — registering here on every restart used to create a new
    # Langfuse version and label it BOTH staging and production unconditionally,
    # bypassing the eval gate entirely and making the version number track
    # container restarts instead of actual prompt changes. Bootstrap a fresh
    # environment with `docker compose exec api python -m scripts.register_prompts`
    # (already documented in README.md / GETTING-STARTED.md as a one-time step).
    await init_graph()
    logger.info("RegWatch graph initialized")
    yield


app = FastAPI(title="RegWatch API", lifespan=lifespan, dependencies=[Depends(require_api_key)])

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)



@app.exception_handler(PipelineError)
async def pipeline_error_handler(request, exc: PipelineError):
    logger.error("pipeline error: %s", exc)
    return JSONResponse(status_code=502, content={"status": "error", "error": str(exc)})


_chat_llm = None


def _get_chat_llm():
    """One shared client, built on first use (importing this module needs no API key)."""
    global _chat_llm
    if _chat_llm is None:
        _chat_llm = ChatOpenAI(model=MODEL_CHAT, temperature=0)
    return _chat_llm


SESSION_BUFFER: dict[str, tuple[float, list]] = {}  # thread_id -> (last_access_ts, history)
SESSION_TTL_SECONDS = 60 * 60 * 4  # 4 hours


@app.post("/analyze")
async def analyze_document(file: UploadFile, policy_id: str = Form(...)):
    graph = get_graph()
    document_bytes = await read_pdf_upload(file)
    logger.info("analyze: policy_id=%s file=%s size=%d bytes", policy_id, file.filename, len(document_bytes))
    doc_hash = document_store.put(document_bytes)
    thread_id = f"{policy_id}:{file.filename}"
    run_config = {"configurable": {"thread_id": thread_id}}
    result = await graph.ainvoke(
        {
            "doc_hash": doc_hash,
            "document_name": file.filename,
            "policy_id": policy_id,
            "judge_attempt": 0,
            "output_guardrail_attempt": 0,
        },
        config=run_config,
    )
    if result.get("final_report"):
        logger.info("analyze complete: policy_id=%s", policy_id)
        return result["final_report"]

    # The graph always passes through a human_review interrupt() on a fresh
    # run, so a first call never has final_report — surface the pending
    # review instead of KeyError-ing on a key that was never going to exist.
    state = await graph.aget_state(run_config)
    payload = extract_interrupt_payload(state)
    if payload is not None:
        logger.info("analyze: needs_review policy_id=%s thread_id=%s", policy_id, thread_id)
        return {"status": "needs_review", "thread_id": thread_id, **payload}

    logger.warning("analyze: pipeline ended without a final_report or a pending review, policy_id=%s", policy_id)
    return {"status": "error", "message": "El pipeline terminó sin generar un informe ni pausar para revisión humana."}


@app.post("/analyze/stream")
async def analyze_stream(file: UploadFile, policy_id: str = Form(...), thread_id: str = Form(None)):
    doc_hash = document_store.put(await read_pdf_upload(file))
    if not thread_id:
        thread_id = f"{policy_id}:{file.filename}"
    logger.info("analyze/stream: policy_id=%s file=%s thread_id=%s", policy_id, file.filename, thread_id)
    run_config = {"configurable": {"thread_id": thread_id}}
    init = {
        "doc_hash": doc_hash,
        "document_name": file.filename,
        "policy_id": policy_id,
        "judge_attempt": 0,
        "output_guardrail_attempt": 0,
    }
    graph = get_graph()

    async def event_generator():
        try:
            async for chunk in graph.astream(init, config=run_config, stream_mode="updates"):
                for node_name, node_output in chunk.items():
                    if node_name == "__interrupt__":
                        logger.info("stream: human review triggered thread_id=%s", thread_id)
                        interrupts = node_output if isinstance(node_output, (list, tuple)) else [node_output]
                        payload = interrupts[0].value if hasattr(interrupts[0], "value") else {}
                        # Mark the HITL step as reached in the pipeline before signalling review
                        yield {"event": "node", "data": json.dumps({"node": "human_review_checkpoint"})}
                        yield {"event": "needs_review", "data": json.dumps(payload)}
                    else:
                        logger.info("stream: node=%s thread_id=%s", node_name, thread_id)
                        yield {"event": "node", "data": json.dumps({"node": node_name})}
            logger.info("stream: pipeline complete, fetching final state thread_id=%s", thread_id)
            state = await graph.aget_state(run_config)
            final = state.values.get("final_report", {})
            if final:
                logger.info("stream: done event thread_id=%s has_report=True", thread_id)
                yield {"event": "done", "data": json.dumps(final)}
            else:
                logger.info("stream: pipeline paused at HITL, no done event thread_id=%s", thread_id)
        except Exception as e:
            logger.exception("stream: event_generator error thread_id=%s", thread_id)
            message = str(e) if isinstance(e, PipelineError) else "El análisis falló por un error interno; revisa los logs de la API."
            yield {"event": "done", "data": json.dumps({"status": "error", "error": message})}

    return EventSourceResponse(event_generator())


@app.post("/resume")
async def resume(thread_id: str = Form(...), decision: str = Form(...)):
    if decision not in ("approve", "reject"):
        return {"status": "error", "message": f"Invalid decision '{decision}'. Must be 'approve' or 'reject'."}
    logger.info("resume: thread_id=%s decision=%s", thread_id, decision)
    run_config = {"configurable": {"thread_id": thread_id}}
    result = await get_graph().ainvoke(Command(resume=decision), config=run_config)
    if result.get("final_report"):
        logger.info("resume: completed thread_id=%s", thread_id)
        return {"status": "done", "final_report": result["final_report"]}
    # Reject path: re-analysis ran and HITL triggered again
    state = await get_graph().aget_state(run_config)
    payload = extract_interrupt_payload(state)
    if payload is not None:
        logger.info("resume: re-interrupted thread_id=%s", thread_id)
        return {"status": "needs_review", **payload}
    logger.warning("resume: unexpected state thread_id=%s", thread_id)
    return {"status": "running"}


@app.get("/state/{thread_id}")
async def get_state(thread_id: str):
    run_config = {"configurable": {"thread_id": thread_id}}
    try:
        state = await get_graph().aget_state(run_config)
    except Exception:
        logger.exception("get_state: checkpoint read failed thread_id=%s", thread_id)
        return JSONResponse(status_code=503, content={"status": "error", "error": "No se pudo leer el estado del análisis; inténtalo de nuevo."})
    if not state or not state.values:
        return None  # thread never started
    if state.values.get("final_report"):
        return {"status": "completed", **state.values["final_report"]}
    payload = extract_interrupt_payload(state)
    if payload is not None:
        return {"status": "needs_review", **payload}
    # Checkpoint exists with partial state but no active tasks — run was aborted (e.g. container restart)
    if state.tasks is not None and len(state.tasks) == 0:
        logger.warning("get_state: aborted thread_id=%s", thread_id)
        return {"status": "aborted"}
    return None  # tasks pending but not yet checkpointed (still running)


@app.post("/ingest")
async def ingest():
    """Stream ingestion progress as Server-Sent Events."""
    async def event_gen():
        import asyncio
        for args in REGULATIONS:
            name = args[1]
            try:
                await asyncio.get_running_loop().run_in_executor(None, lambda a=args: ingest_regulation(*a))
                yield {"event": "progress", "data": json.dumps({"regulation": name, "status": "ok"})}
            except Exception as exc:
                logger.exception("ingest: failed %s", name)
                yield {"event": "progress", "data": json.dumps({"regulation": name, "status": "error", "detail": str(exc)})}
        refresh_hybrid_retriever()
        yield {"event": "done", "data": json.dumps({"message": "Ingesta completada", "total": len(REGULATIONS)})}
    return EventSourceResponse(event_gen(), ping=15)


@app.post("/chat")
async def chat(thread_id: str = Form(...), question: str = Form(...)):
    logger.info("chat: thread_id=%s", thread_id)
    question = validate_question(question)
    run_config = {"configurable": {"thread_id": thread_id}}
    report = (await get_graph().aget_state(run_config)).values.get("final_report", {})
    now = time.time()
    # evict stale sessions to prevent unbounded memory growth
    stale = [k for k, (ts, _) in SESSION_BUFFER.items() if now - ts > SESSION_TTL_SECONDS]
    for k in stale:
        del SESSION_BUFFER[k]
    _, history = SESSION_BUFFER.setdefault(thread_id, (now, []))
    SESSION_BUFFER[thread_id] = (now, history)
    response = await _get_chat_llm().ainvoke(build_chat_messages(report, history, question))
    answer = response.content
    history.append({"role": "user", "text": question})
    history.append({"role": "assistant", "text": answer})
    return {"answer": answer}

import asyncio
import json

from regwatch.retrieval import retriever
from regwatch.api import main


def _drain_ingest(monkeypatch, ingest_fn):
    monkeypatch.setattr(main, "REGULATIONS", [("a.pdf", "GDPR"), ("b.pdf", "MiFID II")])
    monkeypatch.setattr(main, "ingest_regulation", ingest_fn)
    events = []

    async def run():
        response = await main.ingest()
        async for event in response.body_iterator:
            events.append(event)

    asyncio.run(run())
    return events


def test_ingest_invalidates_cached_hybrid_retriever(monkeypatch):
    monkeypatch.setattr(retriever, "_hybrid_retriever", object())
    _drain_ingest(monkeypatch, lambda *args: None)
    assert retriever._hybrid_retriever is None


def test_refresh_runs_before_done_event(monkeypatch):
    order = []
    monkeypatch.setattr(main, "refresh_hybrid_retriever", lambda: order.append("refresh"))
    events = _drain_ingest(monkeypatch, lambda *args: order.append("ingest"))
    done_idx = next(i for i, e in enumerate(events) if "completada" in json.dumps(getattr(e, "data", e)))
    assert order == ["ingest", "ingest", "refresh"]
    assert done_idx == len(events) - 1


def test_retriever_is_rebuilt_when_the_corpus_changes_in_the_database(monkeypatch):
    fingerprints = iter([(0, 0), (0, 0), (2100, 900000)])
    built = []
    monkeypatch.setattr(retriever, "_hybrid_retriever", None)
    monkeypatch.setattr(retriever, "_corpus_fingerprint", None)
    monkeypatch.setattr(retriever, "_get_engine", lambda: None)
    monkeypatch.setattr(retriever, "_read_corpus_fingerprint", lambda _e: next(fingerprints))
    monkeypatch.setattr(retriever, "_build_hybrid_retriever", lambda: built.append(1) or object())

    first = retriever.get_hybrid_retriever()
    assert retriever.get_hybrid_retriever() is first and len(built) == 1  # unchanged corpus: cached
    assert retriever.get_hybrid_retriever() is not first and len(built) == 2  # ingested elsewhere: rebuilt


def test_corpus_fingerprint_query_counts_rows_and_text_size():
    from sqlalchemy import create_engine, text

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE langchain_pg_embedding (document TEXT)"))
        assert retriever._read_corpus_fingerprint(engine) == (0, 0)
        conn.execute(text("INSERT INTO langchain_pg_embedding VALUES ('abc'), ('de')"))
    assert retriever._read_corpus_fingerprint(engine) == (2, 5)

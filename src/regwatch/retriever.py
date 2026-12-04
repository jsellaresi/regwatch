import logging

from regwatch.platform.config import DATABASE_URL, MODEL_EMBEDDINGS

logger = logging.getLogger(__name__)

_hybrid_retriever = None
_corpus_fingerprint = None
_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        from sqlalchemy import create_engine

        _engine = create_engine(DATABASE_URL)
    return _engine


def _read_corpus_fingerprint(engine) -> tuple:
    """Row count and total text size of the corpus: changes when any process re-ingests it."""
    from sqlalchemy import text

    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT count(*), coalesce(sum(length(document)), 0) FROM langchain_pg_embedding"
        )).one()
    return tuple(row)


def _load_chunks_from_db(engine) -> list:
    from langchain_core.documents import Document
    from sqlalchemy import text

    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT document, cmetadata FROM langchain_pg_embedding"
        )).fetchall()
    docs = [Document(page_content=r[0], metadata=r[1] or {}) for r in rows]
    logger.info("_load_chunks_from_db: %d documents loaded", len(docs))
    return docs


def _build_hybrid_retriever():
    from langchain_openai import OpenAIEmbeddings
    from langchain_community.vectorstores import PGVector
    from langchain_community.retrievers import BM25Retriever
    from langchain_classic.retrievers import EnsembleRetriever
    embeddings = OpenAIEmbeddings(model=MODEL_EMBEDDINGS)
    vectorstore = PGVector(
        connection_string=DATABASE_URL,
        embedding_function=embeddings,
        collection_name="regulations",
    )
    semantic = vectorstore.as_retriever(search_kwargs={"k": 20})

    chunks = _load_chunks_from_db(_get_engine())
    if not chunks:
        logger.warning("No regulation chunks in DB — using semantic-only retrieval")
        return semantic

    bm25 = BM25Retriever.from_documents(chunks)
    bm25.k = 20
    return EnsembleRetriever(retrievers=[semantic, bm25], weights=[0.5, 0.5])


def get_hybrid_retriever():
    """Lazily build the hybrid (semantic + BM25) retriever on first real use, and rebuild it
    when the corpus changed in the database (e.g. the CLI ingestion ran in another process),
    since BM25 is an in-memory snapshot. Importing this module must not touch the database."""
    global _hybrid_retriever, _corpus_fingerprint
    fingerprint = _read_corpus_fingerprint(_get_engine())
    if _hybrid_retriever is None or fingerprint != _corpus_fingerprint:
        _hybrid_retriever = _build_hybrid_retriever()
        _corpus_fingerprint = fingerprint
    return _hybrid_retriever


def refresh_hybrid_retriever():
    """Force a rebuild on next get_hybrid_retriever() call — e.g. after /ingest
    adds new regulation chunks, so BM25 doesn't stay stale until a restart."""
    global _hybrid_retriever
    _hybrid_retriever = None

"""RAG knowledge base. Heavy imports are lazy so tests and CI stay light."""
import glob
import importlib.util
import logging
import os
import threading

log = logging.getLogger("support")
MIN_SCORE = 0.25  # cosine similarity; tuned with the eval set
_col = None
_lock = threading.Lock()


def _collection():
    """Build the index once. The lock stops a request and the startup warm-up from building it twice."""
    global _col
    with _lock:
        if _col is None:
            import chromadb
            mode = os.getenv("EMBEDDINGS", "").lower()
            if mode not in ("st", "onnx"):
                # auto: use sentence-transformers if it is installed (your local venv), otherwise ONNX (Render)
                mode = "st" if importlib.util.find_spec("sentence_transformers") else "onnx"
            log.info("Loading embedding model (%s). First time can take a minute...", mode)
            if mode == "st":
                from chromadb.utils import embedding_functions
                ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
            else:
                # same all-MiniLM-L6-v2 model via ONNX: no PyTorch, far less memory
                from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
                ef = DefaultEmbeddingFunction()
            col = chromadb.EphemeralClient().get_or_create_collection(
                "support_kb", embedding_function=ef, metadata={"hnsw:space": "cosine"})
            docs = list(_chunks())
            col.add(ids=[f"c{i}" for i in range(len(docs))],
                    documents=[d for d, _ in docs],
                    metadatas=[{"source": s} for _, s in docs])
            _col = col
            log.info("Knowledge base ready (%d chunks)", len(docs))
    return _col


def warmup():
    """Load the embedding model and build the index ahead of the first customer message."""
    _collection()


def _chunks():
    for path in glob.glob(os.path.join(os.path.dirname(__file__), "data", "kb", "*.md")):
        text = open(path, encoding="utf-8").read()
        title, *sections = text.split("\n## ")
        title = title.lstrip("# ").strip()
        for s in sections:
            heading, _, body = s.partition("\n")
            yield f"{title} - {heading.strip()}: {body.strip()}", os.path.basename(path)


def search(query: str, k: int = 3):
    r = _collection().query(query_texts=[query], n_results=k)
    return [{"text": d, "source": m["source"], "score": round(1 - dist, 3)}
            for d, m, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])]

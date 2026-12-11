"""RAG knowledge base. Heavy imports are lazy so tests and CI stay light."""
import glob
import os

MIN_SCORE = 0.25  # cosine similarity; tuned with the eval set
_col = None


def _collection():
    global _col
    if _col is None:
        import chromadb
        from chromadb.utils import embedding_functions
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        _col = chromadb.EphemeralClient().get_or_create_collection(
            "support_kb", embedding_function=ef, metadata={"hnsw:space": "cosine"})
        docs = list(_chunks())
        _col.add(ids=[f"c{i}" for i in range(len(docs))],
                 documents=[d for d, _ in docs],
                 metadatas=[{"source": s} for _, s in docs])
    return _col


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

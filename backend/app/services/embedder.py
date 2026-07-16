"""
Local embedding via sentence-transformers (BAAI/bge-m3), replacing the Gemini
Embedding API. Runs on-device (GPU if available), so ingestion is no longer
throttled by, or vulnerable to, Gemini rate limits / 503s.

BAAI/bge-m3 is multilingual (strong on Bengali + English, this app's actual
content) and 1024-dimensional — see settings.EMBEDDING_DIMENSIONS, which must
match. Chat/exam-generation LLM calls are unaffected; only vector embedding
moved off Gemini.
"""
import logging
import threading

from app.core.config import settings

logger = logging.getLogger("app.embedder")

_model = None
_model_lock = threading.Lock()


def _get_model():
    """Lazily load the model once per process (it's a multi-GB download/load —
    never construct it per-request)."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer
                logger.info(f"Loading local embedding model: {settings.EMBEDDING_MODEL} ...")
                _model = SentenceTransformer(settings.EMBEDDING_MODEL)
                logger.info(f"Embedding model loaded on device: {_model.device}")
    return _model


class Embedder:
    def __init__(self):
        self.batch_size = max(1, settings.EMBEDDING_BATCH_SIZE)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        model = _get_model()
        embeddings = model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,  # cosine similarity, matches Chroma's hnsw:space=cosine
            show_progress_bar=False,
        )
        return embeddings.tolist()

    def embed_query(self, text: str) -> list[float]:
        model = _get_model()
        embedding = model.encode(text, normalize_embeddings=True, show_progress_bar=False)
        return embedding.tolist()

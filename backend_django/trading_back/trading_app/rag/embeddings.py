"""
Text -> 384-dim vectors.

Default: sentence-transformers all-MiniLM-L6-v2, run locally on CPU. The model
(~90 MB) downloads once from Hugging Face on first use and is cached.

EMBEDDING_BACKEND=hashing gives a dependency-free bag-of-words embedding. It is
only for tests or machines that cannot install torch; retrieval quality is lower.
"""
import hashlib
import math
import re
import threading

from ..models import EMBEDDING_DIM
from . import config

_model = None
_lock = threading.Lock()


def _st_model():
    global _model
    with _lock:
        if _model is None:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(config.EMBEDDING_MODEL, device='cpu')
    return _model


_WORD = re.compile(r"[a-z0-9]+")


def _hash_embed(text):
    vec = [0.0] * EMBEDDING_DIM
    words = _WORD.findall(text.lower())
    for w in words + [a + '_' + b for a, b in zip(words, words[1:])]:
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        vec[h % EMBEDDING_DIM] += 1.0 if (h >> 9) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_texts(texts, batch_size=32):
    """Embed a list of strings; returns a list of float lists (unit length)."""
    if not texts:
        return []
    if config.EMBEDDING_BACKEND == 'hashing':
        return [_hash_embed(t) for t in texts]
    vectors = _st_model().encode(list(texts), batch_size=batch_size,
                                 normalize_embeddings=True, show_progress_bar=len(texts) > 64)
    return [v.tolist() for v in vectors]


def embed_query(text):
    return embed_texts([text])[0]


def backend_name():
    return 'hashing (test only)' if config.EMBEDDING_BACKEND == 'hashing' else config.EMBEDDING_MODEL

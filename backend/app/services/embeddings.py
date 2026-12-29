"""Text embeddings.

Primary: a pretrained Sentence Transformers model (no fine-tuning; integration only).
Fallback: a deterministic feature-hashing embedder, used when sentence-transformers / torch
are not installed (e.g. lightweight local development). The active backend name is stored
with every chunk and vector so results are never mixed across backends.
"""
from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache

import numpy as np

from app.core.config import settings

log = logging.getLogger("zenith.embeddings")
_lock = threading.Lock()


class HashingEmbedder:
    name = "hashing-v1-384"
    dim = 384

    def __init__(self):
        from sklearn.feature_extraction.text import HashingVectorizer

        self.vec = HashingVectorizer(n_features=self.dim, alternate_sign=True, norm=None, ngram_range=(1, 2),
                                     token_pattern=r"(?u)\b\w+\b", lowercase=True)

    def encode(self, texts: list[str]) -> np.ndarray:
        m = self.vec.transform(texts).toarray().astype(np.float32)
        m = np.sign(m) * np.log1p(np.abs(m))
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return m / norms


class STEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.dim = int(self.model.get_sentence_embedding_dimension())
        self.name = f"st:{model_name.split('/')[-1]}"

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)


@lru_cache
def get_embedder():
    with _lock:
        if settings.environment != "test":
            try:
                return STEmbedder(settings.embedding_model)
            except Exception as e:  # ImportError or model download failure
                log.warning("Sentence Transformers unavailable (%s); using hashing fallback embedder", e)
        return HashingEmbedder()


def embed(texts: list[str]) -> np.ndarray:
    return get_embedder().encode([re.sub(r"\s+", " ", t)[:4000] for t in texts])


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1.0))

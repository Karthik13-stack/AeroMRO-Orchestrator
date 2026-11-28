"""Vector embeddings: sentence-transformers when importable, else a TF-IDF 1-2gram fallback."""
from __future__ import annotations

from typing import Protocol

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .bm25 import tokenize


class Embedder(Protocol):
    name: str

    def fit(self, texts: list[str]) -> "Embedder": ...
    def encode(self, texts: list[str]) -> np.ndarray: ...


class TfidfEmbedder:
    name = "tfidf-1-2gram"

    def __init__(self) -> None:
        self.vec = TfidfVectorizer(analyzer=lambda s: _ngrams(s), norm="l2", sublinear_tf=True)

    def fit(self, texts: list[str]) -> "TfidfEmbedder":
        self.vec.fit(texts)
        return self

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.vec.transform(texts).toarray()


def _ngrams(text: str) -> list[str]:
    toks = tokenize(text)
    return toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]


class SentenceTransformerEmbedder:
    """Used only if sentence-transformers is installed (never exercised in the offline test-suite)."""

    name = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer  # lazy
        self.model = SentenceTransformer("all-MiniLM-L6-v2")

    def fit(self, texts: list[str]) -> "SentenceTransformerEmbedder":
        return self

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True))


def make_embedder(prefer_transformers: bool = True) -> Embedder:
    if prefer_transformers:
        try:
            import sentence_transformers  # noqa: F401
            return SentenceTransformerEmbedder()
        except Exception:  # noqa: BLE001 - not installed or model not downloadable offline
            pass
    return TfidfEmbedder()

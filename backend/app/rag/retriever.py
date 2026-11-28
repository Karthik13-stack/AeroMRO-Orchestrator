"""Hybrid retrieval: BM25 + vector, reciprocal-rank fusion (k=60), deterministic rerank."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

import numpy as np

from .bm25 import BM25
from .corpus import Corpus
from .embed import Embedder, make_embedder
from .rerank import rerank_score

RRF_K = 60
MIN_RERANK = 0.30
TOP_K = 6


@dataclass
class Hit:
    chunk_id: str
    score: float
    bm25_rank: Optional[int] = None
    vec_rank: Optional[int] = None


class HybridRetriever:
    def __init__(self, corpus: Corpus, embedder: Optional[Embedder] = None, min_rerank: float = MIN_RERANK):
        self.corpus = corpus
        self.chunks = corpus.chunks
        texts = [c.text for c in self.chunks]
        self.bm25 = BM25(texts)
        self.embedder = (embedder or make_embedder()).fit(texts)
        self.matrix = self.embedder.encode(texts)
        self.min_rerank = min_rerank

    @property
    def embedder_name(self) -> str:
        return self.embedder.name

    def _vector_scores(self, query: str) -> np.ndarray:
        q = self.embedder.encode([query])[0]
        n = np.linalg.norm(q)
        if n == 0:
            return np.zeros(len(self.chunks))
        return self.matrix @ (q / n) / np.maximum(np.linalg.norm(self.matrix, axis=1), 1e-12)

    def _ranks(self, scores: np.ndarray) -> dict[int, int]:
        order = np.argsort(-scores, kind="stable")
        return {int(i): r + 1 for r, i in enumerate(order) if scores[i] > 0}

    def search(self, query: str, top_k: int = TOP_K, mode: Literal["hybrid", "bm25", "vector"] = "hybrid") -> list[Hit]:
        bm = np.asarray(self.bm25.scores(query))
        vc = self._vector_scores(query)
        br, vr = self._ranks(bm), self._ranks(vc)
        if mode == "bm25":
            return [Hit(self.chunks[i].chunk_id, float(bm[i]), br[i], vr.get(i)) for i in sorted(br, key=br.get)[:top_k]]
        if mode == "vector":
            return [Hit(self.chunks[i].chunk_id, float(vc[i]), br.get(i), vr[i]) for i in sorted(vr, key=vr.get)[:top_k]]
        fused: dict[int, float] = {}
        for ranks in (br, vr):
            for i, r in ranks.items():
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + r)
        if not fused:
            return []
        fmax = max(fused.values())
        hits = []
        for i, f in fused.items():
            c = self.chunks[i]
            d = self.corpus.docs[c.doc_key]
            s = rerank_score(query, c.text, d.title, d.doc_id, f / fmax)
            if s >= self.min_rerank:
                hits.append(Hit(c.chunk_id, s, br.get(i), vr.get(i)))
        hits.sort(key=lambda h: (-h.score, h.chunk_id))
        return hits[:top_k]

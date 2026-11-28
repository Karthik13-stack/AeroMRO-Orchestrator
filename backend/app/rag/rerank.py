"""Deterministic feature reranker: 0.40 fused + 0.25 coverage + 0.15 bigram + 0.10 title + 0.10 identifier."""
from __future__ import annotations

import re

from .bm25 import tokenize

W_FUSED, W_COVER, W_BIGRAM, W_TITLE, W_IDENT = 0.40, 0.25, 0.15, 0.10, 0.10
_IDENT = re.compile(r"[a-z]+-[a-z0-9]+(?:-[a-z0-9]+)+|mod-\d+", re.I)


def _content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if "-" not in t]


def rerank_score(query: str, text: str, title: str, doc_id: str, fused_norm: float) -> float:
    q = set(_content_tokens(query))
    c = _content_tokens(text)
    cs = set(c)
    coverage = len(q & cs) / len(q) if q else 0.0
    qb = {a + " " + b for a, b in zip(_content_tokens(query), _content_tokens(query)[1:])}
    cb = {a + " " + b for a, b in zip(c, c[1:])}
    bigram = len(qb & cb) / len(qb) if qb else 0.0
    ts = set(_content_tokens(title))
    title_s = len(q & ts) / len(q) if q else 0.0
    ids = {m.lower() for m in _IDENT.findall(query)}
    haystack = (text + " " + doc_id).lower()
    ident = (sum(1 for i in ids if i in haystack) / len(ids)) if ids else 0.0
    return W_FUSED * fused_norm + W_COVER * coverage + W_BIGRAM * bigram + W_TITLE * title_s + W_IDENT * ident

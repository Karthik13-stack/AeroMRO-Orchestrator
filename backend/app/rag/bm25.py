"""Minimal BM25 (Okapi) with an identifier-preserving tokeniser."""
from __future__ import annotations

import math
import re
from collections import Counter

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STOP = {"the", "a", "an", "of", "to", "and", "or", "in", "on", "for", "is", "be", "at", "by", "with", "as", "if",
        "any", "per", "that", "this", "shall", "after", "within", "are", "from", "than", "not"}


def tokenize(text: str) -> list[str]:
    """Lowercase tokens; hyphenated identifiers (e.g. spar-fit-7001) yield the whole token AND its parts."""
    out: list[str] = []
    for tok in _TOKEN.findall(text.lower().replace("_", "-")):
        if "-" in tok:
            out.append(tok)
            out.extend(p for p in tok.split("-") if p)
        else:
            out.append(tok)
    return [t for t in out if t not in STOP]


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tokens = [tokenize(d) for d in docs]
        self.tf = [Counter(t) for t in self.tokens]
        self.dl = [len(t) for t in self.tokens]
        self.avgdl = (sum(self.dl) / len(self.dl)) if docs else 0.0
        df: Counter = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for tf, dl in zip(self.tf, self.dl):
            s = 0.0
            for w in q:
                f = tf.get(w, 0)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1)))
            out.append(s)
        return out

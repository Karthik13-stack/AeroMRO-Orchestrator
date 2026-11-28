"""Synthetic regulatory corpus loader (validates supersession references and labels)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

CORPUS_PATH = Path(__file__).parent / "corpus" / "synthetic_corpus.json"
NOTICE = "ALL DOCUMENTS ARE SYNTHETIC. Nothing in this corpus is real regulatory or maintenance data."


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_key: str
    text: str


@dataclass
class Document:
    doc_id: str
    revision: str
    kind: str
    title: str
    component_types: list[str]
    superseded_by: Optional[str]
    interval_cycles: Optional[int]
    effectivity: dict
    chunks: list[Chunk] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.doc_id}@{self.revision}"


class CorpusError(ValueError):
    pass


class Corpus:
    def __init__(self, documents: list[Document]):
        self.docs: dict[str, Document] = {}
        for d in documents:
            if d.key in self.docs:
                raise CorpusError(f"duplicate document {d.key}")
            self.docs[d.key] = d
        self.chunks: list[Chunk] = [c for d in documents for c in d.chunks]
        self.chunk_by_id = {c.chunk_id: c for c in self.chunks}
        if len(self.chunk_by_id) != len(self.chunks):
            raise CorpusError("duplicate chunk ids")
        for d in documents:
            for c in d.chunks:
                if not c.text.startswith("SYNTHETIC"):
                    raise CorpusError(f"chunk {c.chunk_id} is not labelled SYNTHETIC")
            if d.superseded_by and d.superseded_by not in self.docs:
                raise CorpusError(f"{d.key} is superseded by unknown document {d.superseded_by}")
        for d in documents:  # cycle check
            seen, cur = set(), d
            while cur.superseded_by:
                if cur.key in seen:
                    raise CorpusError(f"supersession cycle through {cur.key}")
                seen.add(cur.key)
                cur = self.docs[cur.superseded_by]

    @classmethod
    def load(cls, path: Path | str = CORPUS_PATH) -> "Corpus":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        docs = []
        for r in raw["documents"]:
            d = Document(doc_id=r["doc_id"], revision=r["revision"], kind=r["kind"], title=r["title"],
                         component_types=r["component_types"], superseded_by=r.get("superseded_by"),
                         interval_cycles=r.get("interval_cycles"), effectivity=r["effectivity"])
            d.chunks = [Chunk(c["chunk_id"], d.key, c["text"]) for c in r["chunks"]]
            docs.append(d)
        return cls(docs)

    def head_of(self, doc_key: str) -> tuple[Document, list[str]]:
        """Follow the supersession chain; returns (head document, keys passed through)."""
        path, cur = [], self.docs[doc_key]
        while cur.superseded_by:
            path.append(cur.key)
            cur = self.docs[cur.superseded_by]
        return cur, path

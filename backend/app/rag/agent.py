"""Compliance & Retrieval agent (agentic RAG): plan -> retrieve -> verify effectivity/supersession -> cite.

The LLM only proposes *search queries*. Citations, revisions and applicability are built from the
real corpus by deterministic code, so a hostile or useless plan cannot fabricate a citation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from ..core.llm import LLM
from ..core.runctx import record_step
from ..core.schemas import Citation, MandatoryTask, RAGPlan
from ..core.validation import validate_with_retry
from .corpus import Document
from .effectivity import check_effectivity
from .retriever import HybridRetriever

AGENT = "compliance"
KIND_ORDER = {"AD": 0, "MPD": 1, "AMM": 2}
MAX_CITATIONS = 2


@dataclass
class ComponentContext:
    component_id: str
    component_type: str
    component_label: str
    part_number: str
    msn: int
    mods: list[str] = field(default_factory=list)


@dataclass
class RagResult:
    status: str  # "OK" | "NO_APPLICABLE_TASKS"
    tasks: list[MandatoryTask]
    set_aside: list[dict[str, str]]
    queries: list[str]


def coverage_queries(label: str) -> list[str]:
    """Always-on queries so a poor plan can never hide a mandatory directive."""
    return [f"{label} airworthiness directive compliance", f"{label} inspection interval",
            f"{label} inspection procedure"]


class ComplianceAgent:
    def __init__(self, retriever: HybridRetriever, llm: LLM, max_attempts: int = 3):
        self.retriever, self.llm, self.max_attempts = retriever, llm, max_attempts

    def run(self, ctx: ComponentContext) -> RagResult:
        corpus = self.retriever.corpus
        payload = {"component_label": ctx.component_label, "part_number": ctx.part_number,
                   "component_type": ctx.component_type}
        plan = validate_with_retry(
            RAGPlan, lambda a, e: self.llm.complete_json("rag_plan", payload, RAGPlan.model_json_schema()),
            task="rag_plan", agent=AGENT, max_attempts=self.max_attempts)
        queries = list(dict.fromkeys(plan.queries + coverage_queries(ctx.component_label)))
        record_step(AGENT, "rag_plan", {"llm_queries": plan.queries, "all_queries": queries})

        score: dict[str, float] = {}
        retrieved_docs: list[str] = []
        for q in queries:
            hits = self.retriever.search(q)
            record_step(AGENT, "rag_retrieve", {"query": q, "hits": [{"chunk_id": h.chunk_id, "score": round(h.score, 3)} for h in hits]})
            for h in hits:
                score[h.chunk_id] = max(score.get(h.chunk_id, 0.0), h.score)
                key = corpus.chunk_by_id[h.chunk_id].doc_key
                if key not in retrieved_docs:
                    retrieved_docs.append(key)

        heads: dict[str, Document] = {}
        applic: dict[str, Any] = {}
        aside: list[dict[str, str]] = []
        for key in retrieved_docs:
            doc = corpus.docs[key]
            if ctx.component_type not in doc.component_types:
                aside.append({"doc_id": doc.doc_id, "revision": doc.revision, "reason": "not for this component type"})
                record_step(AGENT, "rag_verify", {"doc": key, "result": "skipped", "reason": "component type mismatch"})
                continue
            head, path = corpus.head_of(key)
            if path:
                aside.append({"doc_id": doc.doc_id, "revision": doc.revision, "reason": f"superseded by {head.key}"})
                record_step(AGENT, "rag_verify", {"doc": key, "result": "superseded", "followed_to": head.key, "chain": path})
            if head.key in heads or head.key in applic:
                continue
            check = check_effectivity(head.effectivity, ctx.msn, ctx.part_number, ctx.mods)
            record_step(AGENT, "rag_verify", {"doc": head.key, "result": "applicable" if check.passed else "not_applicable",
                                              "details": check.details})
            if check.passed:
                heads[head.key] = head
                applic[head.key] = check
            else:
                applic[head.key] = None
                aside.append({"doc_id": head.doc_id, "revision": head.revision, "reason": f"not applicable: {check.details}"})

        tasks: list[MandatoryTask] = []
        for key, head in heads.items():
            chunks = sorted(head.chunks, key=lambda c: (-score.get(c.chunk_id, 0.0), c.chunk_id))[:MAX_CITATIONS]
            cites = [Citation(doc_id=head.doc_id, revision=head.revision, chunk_id=c.chunk_id, title=head.title, text=c.text)
                     for c in chunks]
            tasks.append(MandatoryTask(task_id=f"TASK-{head.doc_id}", doc_id=head.doc_id, kind=head.kind,  # type: ignore[arg-type]
                                       title=head.title, description=chunks[0].text, interval_cycles=head.interval_cycles,
                                       citations=cites, applicability=applic[key]))
            record_step(AGENT, "rag_cite", {"task": f"TASK-{head.doc_id}", "citations": [c.chunk_id for c in cites]})
        tasks.sort(key=lambda t: (KIND_ORDER[t.kind], t.doc_id))
        status = "OK" if tasks else "NO_APPLICABLE_TASKS"
        return RagResult(status, tasks, aside, queries)

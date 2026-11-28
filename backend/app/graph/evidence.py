"""Evidence panels and the digest that binds them into the signed proposal hash."""
from __future__ import annotations

from typing import Any

from ..core.canonical import canonical_hash

PANELS = ("anomaly", "twin", "citations", "logistics", "reasoning")


def evidence_digest(panels: dict[str, Any], reasoning_head: str) -> str:
    return canonical_hash({"anomaly": panels["anomaly"], "twin": panels["twin"], "citations": panels["citations"],
                           "logistics": panels["logistics"], "reasoning_head": reasoning_head})


def build_panels(anomaly: dict, rul: dict, curve: dict | None, rag: dict, logistics: dict, steps: list[dict]) -> tuple[dict[str, Any], str]:
    head = steps[-1]["step_hash"] if steps else "0" * 64
    panels: dict[str, Any] = {
        "anomaly": anomaly,
        "twin": {"rul": rul, "curve": curve},
        "citations": {"tasks": rag["tasks"], "set_aside": rag["set_aside"], "queries": rag["queries"]},
        "logistics": logistics,
        "reasoning": {"steps": steps, "head_hash": head},
    }
    return panels, head

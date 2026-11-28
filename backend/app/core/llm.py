"""Pluggable LLM backend. Default is a deterministic offline MockLLM.

The LLM is used ONLY for planning queries and a short logistics narrative. It never
produces citations, effectivity, stock levels or signatures.
"""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Optional, Protocol


class LLM(Protocol):
    name: str

    def complete_json(self, task: str, payload: dict[str, Any], schema: dict[str, Any] | None = None) -> Any: ...


def _default_rag_plan(p: dict[str, Any]) -> dict[str, Any]:
    comp = p.get("component_label", "component")
    pn = p.get("part_number", "")
    return {"queries": [
        f"{comp} inspection task {pn}".strip(),
        f"{comp} fatigue crack inspection interval",
        f"{comp} mandatory directive",
    ]}


def _default_narrative(p: dict[str, Any]) -> dict[str, Any]:
    return {"rationale": (
        f"Slot {p.get('slot', 'n/a')} chosen as earliest availability at least 24 h out; "
        f"{p.get('n_tech', 0)} technician(s) cover the required certifications; "
        f"{p.get('n_parts', 0)} part line(s) and {p.get('n_tools', 0)} tool(s) are held tentatively until signature."
    )}


class MockLLM:
    name = "mock"

    def __init__(self, handlers: dict[str, Callable[[dict[str, Any]], Any]] | None = None, flaky_failures: int = 0):
        self.handlers: dict[str, Callable[[dict[str, Any]], Any]] = {
            "rag_plan": _default_rag_plan, "logistics_narrative": _default_narrative}
        self.handlers.update(handlers or {})
        self.flaky_failures = flaky_failures
        self.calls: dict[str, int] = {}

    def complete_json(self, task: str, payload: dict[str, Any], schema: dict[str, Any] | None = None) -> Any:
        n = self.calls.get(task, 0) + 1
        self.calls[task] = n
        if n <= self.flaky_failures:
            return {"unexpected": "invalid output"}
        if task not in self.handlers:
            raise KeyError(f"MockLLM has no handler for task {task!r}")
        return self.handlers[task](payload)


class AnthropicLLM:
    """Claude backend (used only when ANTHROPIC_API_KEY is set). Never exercised offline."""

    name = "anthropic"

    def __init__(self, api_key: str, model: str = "claude-sonnet-5-5"):
        import anthropic  # lazy import

        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def complete_json(self, task: str, payload: dict[str, Any], schema: dict[str, Any] | None = None) -> Any:
        prompt = (
            f"Task: {task}\nInput (JSON): {json.dumps(payload)}\n"
            f"Reply with ONLY a JSON object matching this JSON schema: {json.dumps(schema or {})}"
        )
        msg = self._client.messages.create(model=self._model, max_tokens=800,
                                           messages=[{"role": "user", "content": prompt}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1])


def get_llm(api_key: Optional[str] = None) -> LLM:
    key = api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")
    if key:
        try:
            return AnthropicLLM(key)
        except ImportError:
            pass
    return MockLLM()

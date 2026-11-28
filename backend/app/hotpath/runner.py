"""Hot-path runner: window-by-window, deterministic, never awaits the warm path."""
from __future__ import annotations

from typing import Any, Callable, Optional

from ..core.schemas import AnomalyEvent
from .detector import Detector
from .models import TelemetryWindow


def process_flight(detector: Detector, windows: list[TelemetryWindow],
                   on_event: Callable[[AnomalyEvent], None] | None = None) -> list[AnomalyEvent]:
    """Synchronous, in-memory only. Used by the live runtime and by tests."""
    events: list[AnomalyEvent] = []
    for w in windows:
        ev = detector.process(w)
        if ev is not None:
            events.append(ev)
            if on_event:
                on_event(ev)
    return events


async def run_hotpath(source: Any, detector: Detector, anomaly_bus: Any, *,
                      on_window: Callable[[TelemetryWindow, Optional[AnomalyEvent]], None] | None = None) -> int:
    """Consume windows from ``source`` until a ``None`` sentinel. Events go to ``anomaly_bus`` with
    ``publish_nowait`` (non-blocking), so a slow or absent warm path cannot stall ingestion."""
    n = 0
    while True:
        w = await source.get()
        if w is None:
            return n
        ev = detector.process(w)
        n += 1
        if ev is not None:
            anomaly_bus.publish_nowait(ev)
        if on_window is not None:
            on_window(w, ev)

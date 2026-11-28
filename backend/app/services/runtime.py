"""Runtime: hot path (sync, in-memory) + warm path (async consumer) + simulator control.

The hot path never awaits the warm path: events go to a bounded bus with publish_nowait and the warm
consumer (a separate asyncio task) runs the agent graph in a worker thread.
"""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..api.ws import Hub
from ..config import Settings
from ..core.schemas import SEVERITY_RANK, AnomalyEvent
from ..db.models import Telemetry
from ..hotpath.detector import Detector
from ..hotpath.models import CHANNELS
from ..hotpath.simulator import FleetSimulator
from ..hotpath.stream import InProcessStream, make_stream
from . import fleet
from .system import System

log = logging.getLogger("aeromro.runtime")
SERIES_MAX = 400


class Runtime:
    def __init__(self, system: System, hub: Hub):
        self.system, self.hub = system, hub
        s = system.settings
        self.settings: Settings = s
        self.sim = FleetSimulator(s.sim_aircraft, s.sim_seed)
        self.detector = Detector()
        self.bus = make_stream("anomaly.events", s.kafka_bootstrap, maxsize=1000)
        self.persist_q = InProcessStream(maxsize=5000)
        self.series: dict[str, deque] = {}
        self.faults: list[dict[str, Any]] = []
        self.paused = False
        self.paused_reason: Optional[str] = None
        self.pending = 0
        self._cond: Optional[asyncio.Condition] = None
        self._tasks: list[asyncio.Task] = []
        self._running = False
        self.loop_active = False  # True while the autonomous simulator loop is running
        self.flights_done = 0

    # ------------------------------------------------------------------ hot path
    def _hot_flight(self) -> None:
        """Process one flight window-by-window. Only in-memory work and non-blocking publishes."""
        windows = self.sim.next_flight()
        acc: dict[tuple[str, str], list[float]] = {}
        flight = windows[0].flight_index
        for w in windows:
            ev = self.detector.process(w)
            x = self.detector.last_mean
            if x is not None:
                st = self.detector.state.get(w.key)
                mu = st.mu if (st and st.frozen) else self.sim.baseline(w.aircraft_id, w.channel, w.phase)
                acc.setdefault((w.aircraft_id, w.channel), []).append(x / mu if mu else 1.0)
                if w.phase == "CRUISE":
                    self.persist_q.publish_nowait({"aircraft_id": w.aircraft_id, "component_id": w.component_id,
                                                   "channel": w.channel, "phase": w.phase, "flight_index": w.flight_index,
                                                   "window_index": w.window_index, "mean": x, "std": float(w.values[w.good].std()) if w.good.any() else 0.0,
                                                   "n_good": int(w.good.sum()), "ts": w.ts})
            if ev is not None:
                self.pending += 1
                self.bus.publish_nowait(ev)
        points = []
        for (ac, ch), vals in acc.items():
            v = sum(vals) / len(vals)
            self.series.setdefault(f"{ac}|{ch}", deque(maxlen=SERIES_MAX)).append([flight, v])
            comp = next(f"{ac}-{c.suffix}" for c in CHANNELS if c.channel == ch)
            points.append({"aircraft_id": ac, "component_id": comp, "channel": ch, "value": round(v, 6)})
        self.flights_done = flight + 1
        self.hub.publish("telemetry.windowed", {"flight": flight, "points": points})

    # ----------------------------------------------------------------- warm path
    async def _warm_loop(self) -> None:
        while True:
            ev: AnomalyEvent = await self.bus.get()
            try:
                await asyncio.to_thread(self.system.stores.save_event, ev)
                self.hub.publish("anomaly.events", ev.model_dump(mode="json"))
                if SEVERITY_RANK[ev.severity] >= SEVERITY_RANK[self.settings.trigger_min_severity]:
                    res = await asyncio.to_thread(self.system.orchestrator.start, ev)
                    log.info("warm path: %s -> %s", ev.event_id, res.get("status"))
                    if res.get("status") == "PENDING_REVIEW" and self.settings.sim_pause_on_proposal:
                        self.paused, self.paused_reason = True, f"proposal {res['proposal_id']} awaiting review"
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - a warm-path failure must never kill the consumer
                log.exception("warm path failed for %s", ev.event_id)
            finally:
                self.pending -= 1
                if self._cond is not None:
                    async with self._cond:
                        self._cond.notify_all()

    async def _persist_loop(self) -> None:
        while True:
            row = await self.persist_q.get()
            batch = [row]
            while True:
                try:
                    batch.append(self.persist_q.get_nowait())
                except asyncio.QueueEmpty:
                    break
            try:
                await asyncio.to_thread(self._write_telemetry, batch)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("telemetry persistence failed")

    def _write_telemetry(self, rows: list[dict[str, Any]]) -> None:
        with Session(self.system.engine) as s, s.begin():
            s.add_all([Telemetry(**r) for r in rows])

    async def _sim_loop(self) -> None:
        while self._running:
            if not self.paused:
                self._hot_flight()
            await asyncio.sleep(self.settings.sim_flight_interval_s)

    # ------------------------------------------------------------------- control
    async def start(self) -> None:
        self._cond = asyncio.Condition()
        self.hub.bind(asyncio.get_running_loop())
        for _ in range(self.settings.sim_warmup_flights):  # build per-aircraft baselines (and chart history) before going live
            self._hot_flight()
        self._running = True
        self._tasks = [asyncio.create_task(self._warm_loop()), asyncio.create_task(self._persist_loop())]
        self.loop_active = self.settings.sim_autostart
        if self.loop_active:
            self._tasks.append(asyncio.create_task(self._sim_loop()))

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def drain(self, timeout: float = 120.0) -> None:
        assert self._cond is not None
        async with self._cond:
            await asyncio.wait_for(self._cond.wait_for(lambda: self.pending <= 0), timeout)

    async def step(self, n: int = 1, wait: bool = False) -> int:
        for _ in range(max(0, n)):
            self._hot_flight()
            await asyncio.sleep(0)  # let the warm/persist consumers run; the hot path never waits on them
        if wait:
            await self.drain()
        return self.sim.flight

    def pause(self, reason: str = "paused by operator") -> None:
        self.paused, self.paused_reason = True, reason

    def resume(self) -> None:
        self.paused, self.paused_reason = False, None

    def inject_fault(self, aircraft_id: str, kind: str, rate: Optional[float]) -> dict[str, Any]:
        f = self.sim.inject_fault(aircraft_id, kind, rate)
        rec = {"aircraft_id": f.aircraft_id, "kind": f.kind, "channel": f.channel, "rate": f.rate, "onset_flight": f.onset_flight,
               "injected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        self.faults = [x for x in self.faults if not (x["aircraft_id"] == aircraft_id and x["channel"] == f.channel)] + [rec]
        self.system.audit.append("operator", "operator", "fault_injected", rec)
        return rec

    def status(self) -> dict[str, Any]:
        return {"flight": self.sim.flight, "paused": self.paused, "loop_active": self.loop_active, "paused_reason": self.paused_reason,
                "pending_warm_events": self.pending, "windows_processed": self.detector.processed_windows,
                "windows_rejected": self.detector.rejected_windows, "interval_s": self.settings.sim_flight_interval_s,
                "aircraft": self.sim.aircraft}

"""Story-page support: the live telemetry frame and a side-effect-free "inject fault" simulation.

The simulation runs the REAL pipeline (detector -> twin -> compliance -> logistics -> compile) on a
throw-away System whose databases live in a temporary directory. It stops at the human gate, so it can
never create a ticket or a signature, and nothing it does reaches the operational database, ERP or audit
chain. The temporary directory is deleted when the run ends.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import shutil
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Optional

from ..core.llm import MockLLM
from ..core.schemas import SEVERITY_RANK
from ..hotpath.detector import CUSUM_WARNING, Detector
from ..hotpath.filters import clean_window_mean
from ..hotpath.models import CHANNEL_BY_NAME, PHASES
from ..hotpath.simulator import FleetSimulator
from ..rag.corpus import Corpus
from .runtime import Runtime
from .system import System, build_system

log = logging.getLogger("aeromro.story")

TELEMETRY_INTERVAL_S = 0.4          # 2.5 Hz
SIM_AIRCRAFT = "AC-002"
SIM_MAX_FLIGHTS = 80
SIM_MAX_RUNS = 20
STAGES = ("anomaly", "twin", "tasks", "draft", "verifier")
SPAR_SUFFIX = "WING-SPAR-FIT-L"


# --------------------------------------------------------------- live telemetry
def _spar_state(rt: Runtime, aircraft_id: str, open_spar: dict[str, str]) -> tuple[Optional[str], float]:
    """(severity or None, CUSUM score) of the left-wing-spar strain channel for one aircraft."""
    severity, score = open_spar.get(aircraft_id), 0.0
    for phase in PHASES:
        st = rt.detector.state.get(f"{aircraft_id}|strain_amp|{phase}")
        if st is None:
            continue
        score = max(score, st.last_score)
        if st.emitted and (severity is None or SEVERITY_RANK[st.emitted] > SEVERITY_RANK[severity]):
            severity = st.emitted
    return severity, score


def telemetry_frame(rt: Runtime) -> dict[str, Any]:
    open_spar = {r["aircraft_id"]: r["severity"] for r in rt.system.stores.list_proposals("PENDING_REVIEW")
                 if r["component_id"].endswith(SPAR_SUFFIX)}
    states = {ac: _spar_state(rt, ac, open_spar) for ac in rt.sim.aircraft}
    flagged = [ac for ac, (sev, _) in states.items() if sev]
    pool = flagged or list(states)
    focus = max(pool, key=lambda ac: states[ac][1]) if flagged else pool[0]
    severity, score = states[focus]

    def reading(channel: str) -> Optional[float]:
        series = rt.series.get(f"{focus}|{channel}")
        if not series:
            return None
        return round(series[-1][1] * rt.sim.baseline(focus, channel, "CRUISE"), 4)

    return {"t": time.time(), "flight": rt.sim.flight, "aircraft_id": focus,
            # pitot and tail accelerometer are not instrumented in this fleet model: null, never invented
            "sensors": {"pitot": None, "eng1_vib": reading("gbox_vib"), "spar_strain": reading("strain_amp"),
                        "tail_acc": None, "hyd_press": reading("hyd_press")},
            "units": {"eng1_vib": CHANNEL_BY_NAME["gbox_vib"].unit, "spar_strain": CHANNEL_BY_NAME["strain_amp"].unit,
                      "hyd_press": CHANNEL_BY_NAME["hyd_press"].unit},
            "spar_baseline": round(rt.sim.baseline(focus, "strain_amp", "CRUISE"), 4),
            "anomaly_score": round(min(1.0, score / CUSUM_WARNING), 4), "cusum": round(score, 3),
            "flagged": bool(severity), "severity": severity, "paused": rt.paused}


# ------------------------------------------------------------------- simulation
class _Spy:
    """Wraps one pipeline dependency and reports the result of one method call."""

    def __init__(self, target: Any, method: str, done: Callable[[Any], None]):
        self._target = target

        def call(*args: Any, **kwargs: Any) -> Any:
            result = getattr(target, method)(*args, **kwargs)
            done(result)
            return result

        setattr(self, method, call)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._target, name)


class SimulationService:
    def __init__(self, system: System):
        self.system = system
        self.runs: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._active: Optional[str] = None
        self._task: Optional[asyncio.Task] = None

    def get(self, run_id: str) -> Optional[dict[str, Any]]:
        run = self.runs.get(run_id)
        return None if run is None else {**run, "stages": list(run["stages"])}

    def start(self) -> str:
        """Begin a run, or return the one already in progress (one at a time keeps the server responsive)."""
        if self._active is not None:
            return self._active
        run_id = f"SIM-{secrets.token_hex(6)}"
        self.runs[run_id] = {"run_id": run_id, "simulation": True, "status": "RUNNING", "stages": [], "error": None}
        while len(self.runs) > SIM_MAX_RUNS:
            self.runs.popitem(last=False)
        self._active = run_id
        self._task = asyncio.get_running_loop().create_task(self._drive(run_id))
        return run_id

    async def stop(self) -> None:
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)

    async def _drive(self, run_id: str) -> None:
        run = self.runs[run_id]
        try:
            await asyncio.to_thread(self._execute, run)
            run["status"] = "DRAFT"
        except Exception as exc:  # noqa: BLE001 - a failed simulation is reported, never raised into the server
            log.exception("simulation %s failed", run_id)
            run["status"], run["error"] = "FAILED", str(exc)[:300]
        finally:
            self._active = None

    @staticmethod
    def _emit(run: dict[str, Any], stage: str, summary: str, data: dict[str, Any]) -> None:
        run["stages"].append({"stage": stage, "summary": summary, "data": data})

    def _execute(self, run: dict[str, Any]) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="aeromro-sim-"))
        sandbox: Optional[System] = None
        try:
            base = self.system.settings
            settings = base.model_copy(update={
                "database_url": f"sqlite:///{(tmp / 'app.db').as_posix()}",
                "erp_database_url": f"sqlite:///{(tmp / 'erp.db').as_posix()}",
                "checkpoint_path": str(tmp / "ck.sqlite"), "erp_write_token": ""})
            sandbox = build_system(settings, llm=MockLLM(), twin=self.system.twin)
            self._pipeline(run, sandbox)
        finally:
            if sandbox is not None:
                sandbox.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def _pipeline(self, run: dict[str, Any], sandbox: System) -> None:
        settings = sandbox.settings
        sim, detector = FleetSimulator(settings.sim_aircraft, settings.sim_seed), Detector()
        aircraft = SIM_AIRCRAFT if SIM_AIRCRAFT in sim.aircraft else sim.aircraft[0]
        trace: list[dict[str, Any]] = []  # one cruise reading per flight, for the story page to replay
        baseline = sim.baseline(aircraft, "strain_amp", "CRUISE")

        def record(windows: list, flagged: bool) -> None:
            for w in windows:
                if w.aircraft_id == aircraft and w.channel == "strain_amp" and w.phase == "CRUISE":
                    mean = clean_window_mean(w.values, w.good)
                    if mean is not None:
                        score = max((detector.state[f"{aircraft}|strain_amp|{p}"].last_score for p in PHASES
                                     if f"{aircraft}|strain_amp|{p}" in detector.state), default=0.0)
                        trace.append({"flight": w.flight_index, "strain": round(mean, 2), "baseline": baseline,
                                      "score": round(min(1.0, score / CUSUM_WARNING), 4), "flagged": flagged})

        for i in range(settings.sim_warmup_flights):
            windows = sim.next_flight()
            for w in windows:
                detector.process(w)
            if i >= settings.sim_warmup_flights - 15:
                record(windows, False)
        sim.inject_fault(aircraft, "strain_amplitude")
        event = None
        for _ in range(SIM_MAX_FLIGHTS):
            windows = sim.next_flight()
            for w in windows:
                ev = detector.process(w)
                if (event is None and ev is not None and ev.component_id == f"{aircraft}-{SPAR_SUFFIX}"
                        and SEVERITY_RANK[ev.severity] >= SEVERITY_RANK[settings.trigger_min_severity]):
                    event = ev
            record(windows, event is not None)
            if event is not None:
                break
        if event is None:
            raise RuntimeError("the injected fault was not detected within the simulated flights")
        self._emit(run, "anomaly", f"{event.severity} on {aircraft} left wing spar at flight {event.flight_index}",
                   {"event": event.model_dump(mode="json"), "trace": trace})

        def twin_done(result: Any) -> None:
            rul = result.rul.model_dump(mode="json")
            curve = result.curve.model_dump(mode="json") if result.curve else None
            self._emit(run, "twin", f"Twin curve updated, RUL p50 {rul['p50_cycles']:.0f} cycles, p05 {rul['p05_cycles']:.0f}",
                       {"rul_p50": rul["p50_cycles"], "rul_p05": rul["p05_cycles"], "unit": "flight cycles",
                        "ood": rul["ood_flag"], "threshold": curve["threshold"] if curve else None, "curve": curve})

        def tasks_done(result: Any) -> None:
            tasks = [t.model_dump(mode="json") for t in result.tasks]
            self._emit(run, "tasks", f"{len(tasks)} tasks attached with citations",
                       {"tasks": [{"task_id": t["task_id"], "kind": t["kind"], "title": t["title"],
                                   "citations": [{k: c[k] for k in ("doc_id", "revision", "chunk_id")} for c in t["citations"]]}
                                  for t in tasks]})

        deps = sandbox.orchestrator.d
        deps.twin = _Spy(deps.twin, "estimate", twin_done)
        deps.compliance = _Spy(deps.compliance, "run", tasks_done)
        outcome = sandbox.orchestrator.start(event)
        row = sandbox.stores.get_proposal_row(outcome["proposal_id"])
        if row is None or row["status"] != "PENDING_REVIEW":
            raise RuntimeError(f"pipeline ended with {outcome.get('status')} instead of a draft: {outcome.get('reason')}")
        proposal, evidence = row["payload"], row["evidence"]
        self._emit(run, "draft", f"DRAFT work package formed: {len(proposal['tasks'])} tasks, "
                                 f"{len(proposal['open_issues'])} open issue(s)",
                   {"proposal_id": outcome["proposal_id"], "status": proposal["status"],
                    "open_issues": proposal["open_issues"], "slot": proposal["slot"]})
        check = verify_citations(proposal["tasks"], evidence["citations"]["set_aside"])
        self._emit(run, "verifier", f"Citation check {check['score']:.2f} ({check['supported']}/{check['checked']} quotes match "
                                    f"the source), {len(check['removed'])} document(s) removed", check)
        if sandbox.erp_backend.list_tickets():
            raise RuntimeError("invariant violated: a simulation produced a ticket")


def verify_citations(tasks: list[dict[str, Any]], set_aside: list[dict[str, str]]) -> dict[str, Any]:
    """Deterministic check, not a language model: each quoted passage must equal the corpus chunk it names.
    'removed' lists the retrieved documents the compliance step excluded from the package."""
    corpus = Corpus.load()
    checked = supported = 0
    for t in tasks:
        for c in t["citations"]:
            checked += 1
            chunk = corpus.chunk_by_id.get(c["chunk_id"])
            supported += int(chunk is not None and chunk.text == c["text"])
    return {"method": "verbatim citation match (deterministic; no LLM verifier)", "checked": checked, "supported": supported,
            "score": round(supported / checked, 4) if checked else 0.0, "removed": set_aside}

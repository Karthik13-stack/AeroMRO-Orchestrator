import ast
import asyncio
import time
from pathlib import Path

import numpy as np
import pytest

from app.hotpath.detector import Detector
from app.hotpath.filters import clean_window_mean, hampel, hampel_loop
from app.hotpath.models import TelemetryWindow
from app.hotpath.runner import process_flight, run_hotpath
from app.hotpath.simulator import FleetSimulator
from app.hotpath.stream import InProcessStream

WARMUP = 60


def run(sim, det, flights):
    events = []
    for _ in range(flights):
        events += process_flight(det, sim.next_flight())
    return events


# ------------------------------------------------------------------ filters
def test_hampel_matches_reference_loop():
    rng = np.random.default_rng(1)
    for _ in range(1500):
        x = rng.normal(100, 5, 20)
        x[rng.random(20) < 0.1] += rng.choice([-80, 80])
        x[rng.random(20) < 0.1] = np.nan
        a, b = hampel(x), hampel_loop(x)
        assert np.allclose(a, b, equal_nan=True)


def test_hampel_removes_spike():
    x = np.full(20, 10.0) + np.linspace(0, 0.1, 20)
    x[8] = 500
    assert hampel(x)[8] < 11


def test_quality_gate_rejects_mostly_bad_windows():
    v = np.ones(20)
    good = np.zeros(20, bool)
    good[:13] = True  # 65 % good
    assert clean_window_mean(v, good) is None
    good[:14] = True  # 70 %
    assert clean_window_mean(v, good) == pytest.approx(1.0)


def test_nonfinite_samples_dropped():
    v = np.ones(20)
    v[0] = np.nan
    v[1] = np.inf
    assert clean_window_mean(v, np.ones(20, bool)) == pytest.approx(1.0)


def test_hampel_is_fast():
    x = np.random.default_rng(0).normal(0, 1, (200, 20))
    t = time.perf_counter()
    hampel(x)
    assert (time.perf_counter() - t) / 200 < 200e-6  # well under the old 490 us/window loop


# ----------------------------------------------------------------- detector
@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_no_false_alarms_on_nominal(seed):
    sim = FleetSimulator(seed=seed)  # includes 1% spikes and 3% bad samples
    assert run(sim, Detector(), 200) == []


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_strain_fault_detected_quickly_on_right_target(seed):
    sim = FleetSimulator(seed=seed)
    det = Detector()
    assert run(sim, det, WARMUP) == []
    sim.inject_fault("AC-002", "strain_amplitude")
    events = run(sim, det, 40)
    assert events, "fault not detected"
    first = events[0]
    assert first.aircraft_id == "AC-002" and first.channel == "strain_amp"
    assert first.flight_index - WARMUP < 8
    assert all(e.aircraft_id == "AC-002" and e.channel == "strain_amp" for e in events)
    assert any(e.severity != "ADVISORY" for e in events)  # escalates
    assert first.observed_mean > first.baseline_mean


def test_hydraulic_fault_detected_downwards():
    sim = FleetSimulator(seed=7)
    det = Detector()
    run(sim, det, WARMUP)
    sim.inject_fault("AC-003", "hydraulic_drift")
    ev = run(sim, det, 20)
    assert ev and ev[0].channel == "hyd_press" and ev[0].aircraft_id == "AC-003"
    assert ev[0].observed_mean < ev[0].baseline_mean and ev[0].flight_index - WARMUP < 8


def test_events_only_on_first_crossing_or_escalation():
    sim = FleetSimulator(seed=3)
    det = Detector()
    run(sim, det, WARMUP)
    sim.inject_fault("AC-001", "strain_amplitude")
    ev = run(sim, det, 40)
    ranks = {"ADVISORY": 1, "CAUTION": 2, "WARNING": 3}
    per_phase = {}
    for e in ev:
        per_phase.setdefault(e.phase, []).append(ranks[e.severity])
    for lst in per_phase.values():
        assert lst == sorted(set(lst))  # strictly escalating, no repeats


def test_deterministic():
    def go():
        sim = FleetSimulator(seed=9)
        det = Detector()
        run(sim, det, WARMUP)
        sim.inject_fault("AC-004", "strain_amplitude")
        return [(e.event_id, e.score) for e in run(sim, det, 20)]

    assert go() == go()


def test_inject_fault_validation():
    sim = FleetSimulator()
    for args in [("AC-099", "strain_amplitude"), ("AC-001", "nope"), ("AC-001", "strain_amplitude", -1.0),
                 ("AC-001", "strain_amplitude", float("nan")), ("AC-001", "strain_amplitude", 5.0)]:
        with pytest.raises(ValueError):
            sim.inject_fault(*args)


def test_event_carries_means_and_window_key():
    sim = FleetSimulator(seed=5)
    det = Detector()
    run(sim, det, WARMUP)
    sim.inject_fault("AC-002", "strain_amplitude")
    e = run(sim, det, 20)[0]
    assert e.window_key == f"{e.component_id}:{e.window_index}"
    assert e.event_id.startswith("EV-AC-002-")


# ------------------------------------------------------------------- streams
async def test_hotpath_processes_everything_with_no_consumer_on_bus():
    sim = FleetSimulator(seed=21)
    src = InProcessStream(maxsize=100)
    bus = InProcessStream(maxsize=3)  # tiny, nobody reads it
    det = Detector()
    task = asyncio.create_task(run_hotpath(src, det, bus))
    total = 0
    for i in range(WARMUP + 25):
        if i == WARMUP:
            sim.inject_fault("AC-002", "strain_amplitude")
            sim.inject_fault("AC-003", "hydraulic_drift")
        for w in sim.next_flight():
            await src.publish(w)
            total += 1
    await src.publish(None)
    n = await asyncio.wait_for(task, 30)
    assert n == total == det.processed_windows
    assert bus.dropped > 0 or bus.qsize() <= 3


async def test_publish_nowait_never_blocks():
    s = InProcessStream(maxsize=2)
    for i in range(10):
        assert s.publish_nowait(i)
    assert s.qsize() == 2 and s.dropped == 8


# ------------------------------------------------------------ structural AST
def test_hotpath_imports_nothing_from_warm_path():
    banned = ("llm", "graph", "twin", "rag", "erp", "services", "anthropic", "langgraph", "torch")
    root = Path(__file__).resolve().parents[1] / "app" / "hotpath"
    for f in root.glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [("." * node.level) + (node.module or "")]
                if node.level == 2 and node.module is None:
                    mods += [".." + a.name for a in node.names]
            for m in mods:
                parts = [p for p in m.replace("..", ".").split(".") if p]
                if f.name == "stream.py" and "aiokafka" in parts:
                    continue
                assert not set(parts) & set(banned), f"{f.name} imports {m}"

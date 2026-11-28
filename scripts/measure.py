"""Measure the headline numbers quoted in VERIFICATION.md (detector, twin, retrieval, graph). Prints JSON.

    python scripts/measure.py
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "tests"))

from app.hotpath.detector import Detector  # noqa: E402
from app.hotpath.runner import process_flight  # noqa: E402
from app.hotpath.simulator import FleetSimulator  # noqa: E402

out: dict = {}


def detector() -> None:
    windows, alarms = 0, 0
    for seed in range(1, 11):
        sim, det = FleetSimulator(seed=seed), Detector()
        for _ in range(260):
            alarms += len(process_flight(det, sim.next_flight()))
        windows += det.processed_windows
    out["detector_nominal"] = {"seeds": 10, "flights_per_seed": 260, "windows_processed": windows, "false_alarms": alarms}
    lat_first, lat_all = [], []
    for seed in range(1, 21):
        sim, det = FleetSimulator(seed=seed), Detector()
        for _ in range(60):
            process_flight(det, sim.next_flight())
        sim.inject_fault("AC-002", "strain_amplitude")
        ev = []
        for _ in range(30):
            ev += process_flight(det, sim.next_flight())
        if ev:
            lat_first.append(ev[0].flight_index - 60 + 1)
            phases = {}
            for e in ev:
                phases.setdefault(e.phase, e.flight_index - 60 + 1)
            lat_all.append(max(phases.values()) if len(phases) == 5 else 99)
    out["detector_strain_fault"] = {"runs": 20, "detected": len(lat_first), "first_event_latency_flights_max": max(lat_first), "first_event_latency_flights_median": float(np.median(lat_first)),
                                    "all_five_phases_flagged_within_flights_max": max(lat_all)}


def twin() -> None:
    from app.twin import paris as P
    from app.twin.train import ensure_weights
    t = ensure_weights(ROOT / "data" / "weights")
    cycles_for = lambda a0, a: float(P.rom_life(a0, P.SIGMA_REF) - P.rom_life(a, P.SIGMA_REF))  # noqa: E731
    errs_pinn, errs_rom = [], []
    for a in (2.0, 3.0, 5.0, 7.0, 9.0):
        for ratio in (1.0, 1.15, 1.3):
            s = 120.0 * ratio
            truth = float(P.truth_life(a, s))
            r = t.estimate("c", a_init_mm=1.5, cycles_now=cycles_for(1.5, a), strain_ratio=ratio, measured_mm=a, seed=1).rul
            errs_pinn.append(abs(r.p50_cycles - truth) / truth)
            errs_rom.append(abs(float(P.rom_life(a, s)) - truth) / truth)
    out["twin_central_estimate_error"] = {"cases": len(errs_pinn), "pinn_max_pct": round(100 * max(errs_pinn), 2), "pinn_mean_pct": round(100 * float(np.mean(errs_pinn)), 2),
                                          "rom_alone_max_pct": round(100 * max(errs_rom), 2), "rom_alone_mean_pct": round(100 * float(np.mean(errs_rom)), 2)}
    rng = np.random.default_rng(2024)
    for refine in (False, True):
        hits, n = 0, 120 if not refine else 40
        for i in range(n):
            a_est, ratio = rng.uniform(2.0, 8.0), rng.uniform(1.0, 1.25)
            s_cur = 120.0 * ratio
            a_true = float(np.clip(a_est * math.exp(0.12 * rng.standard_normal()), 0.6, 9.5))
            s_true = float(np.clip(s_cur * (1 + 0.03 * rng.standard_normal()), P.S_LO, P.S_HI))
            c_true = float(np.clip(0.2 * rng.standard_normal(), -0.6, 0.6))
            truth = float(P.truth_life(a_true, s_true, c_true))
            res = t.estimate("c", a_init_mm=2.0, cycles_now=cycles_for(2.0, a_est), strain_ratio=ratio, seed=i, refine=refine).rul
            hits += truth >= res.p05_cycles
        out[f"twin_p05_coverage_refine_{refine}"] = {"covered": hits, "n": n, "pct": round(100 * hits / n, 1), "target_pct": 95}
    t0 = time.time()
    t.estimate("c", a_init_mm=2.0, cycles_now=cycles_for(2.0, 5.0), strain_ratio=1.1, seed=0, refine=True)
    out["twin_estimate_seconds_with_refinement"] = round(time.time() - t0, 2)
    meta = json.loads((ROOT / "data" / "weights" / "LATEST.json").read_text())
    out["twin_version"] = meta["version"]


def retrieval() -> None:
    from test_rag import LABELLED, recall_at_3
    out["retrieval_recall_at_3"] = {"labelled_queries": len(LABELLED), "hybrid": recall_at_3("hybrid"), "bm25_only": recall_at_3("bm25"), "vector_only": recall_at_3("vector")}


def graph() -> None:
    from app.twin.train import ensure_weights
    from system import Harness
    tw = ensure_weights(ROOT / "data" / "weights")
    with tempfile.TemporaryDirectory() as d:
        h = Harness(Path(d), tw)
        t0 = time.time()
        r = h.start()
        out["graph_seconds_per_proposal_with_refinement"] = round(time.time() - t0, 2)
        out["graph_status"] = r["status"]
        h.s.close()


if __name__ == "__main__":
    for f in (detector, twin, retrieval, graph):
        f()
    print(json.dumps(out, indent=2))

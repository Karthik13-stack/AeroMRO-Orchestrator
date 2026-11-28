"""Deterministic anomaly detector: per aircraft/channel/phase baseline + z + EWMA + CUSUM.

Parameters were chosen by grid search on synthetic nominal data (see VERIFICATION.md):
50-window frozen baseline, CUSUM k=0.75, limits 12/24/48.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import numpy as np

from ..core.schemas import SEVERITY_RANK, AnomalyEvent
from .filters import clean_window_mean
from .models import TelemetryWindow

BASELINE_WINDOWS = 50
EWMA_LAMBDA = 0.3
CUSUM_K = 1.0  # grid search on this simulator: k=0.75 left max nominal CUSUM 11.3 (limit 12); k=1.0 gives 8.5
CUSUM_ADVISORY, CUSUM_CAUTION, CUSUM_WARNING = 12.0, 24.0, 48.0
EWMA_CAUTION = 5.0
Z_CAUTION, Z_WARNING = 8.0, 12.0


@dataclass
class KeyState:
    samples: list[float] = field(default_factory=list)
    mu: float = 0.0
    sd: float = 1.0
    frozen: bool = False
    ewma: float = 0.0
    cpos: float = 0.0
    cneg: float = 0.0
    emitted: Optional[str] = None
    last_score: float = 0.0
    last_z: float = 0.0


def severity_for(cusum: float, ewma: float, z: float) -> Optional[str]:
    if cusum >= CUSUM_WARNING or abs(z) >= Z_WARNING:
        return "WARNING"
    if cusum >= CUSUM_CAUTION or abs(ewma) >= EWMA_CAUTION or abs(z) >= Z_CAUTION:
        return "CAUTION"
    if cusum >= CUSUM_ADVISORY:
        return "ADVISORY"
    return None


class Detector:
    def __init__(self, baseline_windows: int = BASELINE_WINDOWS):
        self.baseline_windows = baseline_windows
        self.state: dict[str, KeyState] = {}
        self.rejected_windows = 0
        self.processed_windows = 0
        self.last_mean: Optional[float] = None  # cleaned mean of the last window (for display)

    def process(self, w: TelemetryWindow) -> Optional[AnomalyEvent]:
        self.processed_windows += 1
        x = clean_window_mean(w.values, w.good)
        self.last_mean = x
        if x is None:
            self.rejected_windows += 1
            return None
        st = self.state.setdefault(w.key, KeyState())
        if not st.frozen:
            st.samples.append(x)
            if len(st.samples) >= self.baseline_windows:
                arr = np.asarray(st.samples)
                st.mu = float(arr.mean())
                st.sd = max(float(arr.std(ddof=1)), 1e-3 * abs(st.mu), 1e-12)
                st.frozen = True
                st.samples = []
            return None
        z = (x - st.mu) / st.sd
        st.ewma = EWMA_LAMBDA * z + (1 - EWMA_LAMBDA) * st.ewma
        st.cpos = max(0.0, st.cpos + z - CUSUM_K)
        st.cneg = max(0.0, st.cneg - z - CUSUM_K)
        cusum = max(st.cpos, st.cneg)
        st.last_score, st.last_z = cusum, z
        sev = severity_for(cusum, st.ewma, z)
        if sev is None:
            if cusum < CUSUM_ADVISORY / 2 and abs(st.ewma) < 1.0:
                st.emitted = None  # re-arm
            return None
        if st.emitted is not None and SEVERITY_RANK[sev] <= SEVERITY_RANK[st.emitted]:
            return None
        st.emitted = sev
        return AnomalyEvent(
            event_id=f"EV-{w.aircraft_id}-{w.component_id}-{w.channel}-{w.phase}-{w.flight_index}-{sev}",
            aircraft_id=w.aircraft_id, component_id=w.component_id, channel=w.channel, phase=w.phase,
            flight_index=w.flight_index, window_index=w.window_index, severity=sev,
            score=round(float(cusum), 4), z=round(float(z), 4), ewma=round(float(st.ewma), 4),
            observed_mean=round(float(x), 6), baseline_mean=round(float(st.mu), 6),
            detected_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def baseline_ready(self, key: str) -> bool:
        st = self.state.get(key)
        return bool(st and st.frozen)

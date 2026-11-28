"""Synthetic fleet telemetry with injectable faults. Deterministic for a given seed."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np

from .models import CHANNEL_BY_NAME, CHANNELS, PHASES, SAMPLES_PER_WINDOW, TelemetryWindow, component_id

SPIKE_RATE, BAD_RATE, SPIKE_SIGMA = 0.01, 0.03, 12.0

FAULT_KINDS = {
    "strain_amplitude": ("strain_amp", +1, 0.008),   # +0.8 % of baseline per flight
    "hydraulic_drift": ("hyd_press", -1, 0.004),     # -0.4 % per flight
}


@dataclass
class Fault:
    aircraft_id: str
    kind: str
    channel: str
    sign: int
    rate: float
    onset_flight: int


class FleetSimulator:
    def __init__(self, n_aircraft: int = 4, seed: int = 42, spikes: bool = True, bad_samples: bool = True):
        if not 1 <= n_aircraft <= 99:
            raise ValueError("n_aircraft must be in 1..99")
        self.aircraft = [f"AC-{i:03d}" for i in range(1, n_aircraft + 1)]
        self.rng = np.random.default_rng(seed)
        self.flight = 0
        self.faults: list[Fault] = []
        self.spikes, self.bad_samples = spikes, bad_samples
        self._t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)

    # ---- faults
    def inject_fault(self, aircraft_id: str, kind: str, rate: float | None = None) -> Fault:
        if aircraft_id not in self.aircraft:
            raise ValueError(f"unknown aircraft {aircraft_id!r}; known: {', '.join(self.aircraft)}")
        if kind not in FAULT_KINDS:
            raise ValueError(f"unknown fault kind {kind!r}; known: {', '.join(FAULT_KINDS)}")
        channel, sign, default_rate = FAULT_KINDS[kind]
        r = default_rate if rate is None else rate
        if not isinstance(r, (int, float)) or not math.isfinite(r) or r <= 0 or r > 0.2:
            raise ValueError("rate must be a finite number in (0, 0.2] (fraction of baseline per flight)")
        f = Fault(aircraft_id, kind, channel, sign, float(r), self.flight)
        self.faults = [x for x in self.faults if not (x.aircraft_id == aircraft_id and x.channel == channel)]
        self.faults.append(f)
        return f

    def clear_faults(self) -> None:
        self.faults.clear()

    def _fault(self, ac: str, channel: str) -> Fault | None:
        for f in self.faults:
            if f.aircraft_id == ac and f.channel == channel:
                return f
        return None

    # ---- generation
    def next_flight(self) -> list[TelemetryWindow]:
        flight = self.flight
        self.flight += 1
        out: list[TelemetryWindow] = []
        ts = (self._t0 + timedelta(hours=2 * flight)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for idx, ac in enumerate(self.aircraft):
            offset = 1.0 + 0.01 * idx
            for spec in CHANNELS:
                fault = self._fault(ac, spec.channel)
                for p, phase in enumerate(PHASES):
                    base = spec.baselines[p] * offset
                    mean = base
                    if fault is not None and flight >= fault.onset_flight:
                        mean = base * (1.0 + fault.sign * fault.rate * (flight - fault.onset_flight + 1))
                    sigma = spec.noise_rel * base
                    vals = mean + sigma * self.rng.standard_normal(SAMPLES_PER_WINDOW)
                    good = np.ones(SAMPLES_PER_WINDOW, dtype=bool)
                    if self.spikes:
                        sp = self.rng.random(SAMPLES_PER_WINDOW) < SPIKE_RATE
                        vals = np.where(sp, mean + SPIKE_SIGMA * sigma * self.rng.choice([-1.0, 1.0], SAMPLES_PER_WINDOW), vals)
                    if self.bad_samples:
                        bad = self.rng.random(SAMPLES_PER_WINDOW) < BAD_RATE
                        vals = np.where(bad, self.rng.uniform(-1e4, 1e4, SAMPLES_PER_WINDOW), vals)
                        good = ~bad
                    out.append(TelemetryWindow(
                        aircraft_id=ac, component_id=component_id(ac, spec), channel=spec.channel, phase=phase,
                        flight_index=flight, window_index=flight * len(PHASES) + p, values=vals, good=good, ts=ts))
        return out

    def baseline(self, aircraft_id: str, channel: str, phase: str) -> float:
        idx = self.aircraft.index(aircraft_id)
        return CHANNEL_BY_NAME[channel].baselines[PHASES.index(phase)] * (1.0 + 0.01 * idx)

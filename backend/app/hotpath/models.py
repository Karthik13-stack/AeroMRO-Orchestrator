"""Hot-path data types (no LLM / agent / twin imports allowed in this package)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

PHASES = ("TAKEOFF", "CLIMB", "CRUISE", "DESCENT", "LANDING")
SAMPLES_PER_WINDOW = 20


@dataclass(frozen=True)
class ChannelSpec:
    suffix: str          # component id suffix
    channel: str
    baselines: tuple[float, ...]  # per phase
    noise_rel: float
    unit: str


CHANNELS: tuple[ChannelSpec, ...] = (
    ChannelSpec("WING-SPAR-FIT-L", "strain_amp", (420.0, 360.0, 250.0, 300.0, 480.0), 0.04, "microstrain"),
    ChannelSpec("HYD-PUMP-1", "hyd_press", (3000.0, 3005.0, 3000.0, 2995.0, 3000.0), 0.006, "psi"),
    ChannelSpec("ENG1-GBOX", "gbox_vib", (2.4, 2.0, 1.5, 1.6, 1.8), 0.05, "ips"),
)
CHANNEL_BY_NAME = {c.channel: c for c in CHANNELS}


def component_id(aircraft_id: str, spec: ChannelSpec) -> str:
    return f"{aircraft_id}-{spec.suffix}"


@dataclass
class TelemetryWindow:
    """One flight phase of one channel: 20 samples plus quality flags."""
    aircraft_id: str
    component_id: str
    channel: str
    phase: str
    flight_index: int
    window_index: int
    values: np.ndarray
    good: np.ndarray
    ts: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.aircraft_id}|{self.channel}|{self.phase}"

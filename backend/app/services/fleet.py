"""Static fleet directory (demo): aircraft, MSNs, mods, components.

Modelled physics component types: WING_SPAR_FITTING only. Demo aircraft are placed mid-life at ~5 mm crack.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..twin import paris as P

COMPONENT_SUFFIX = {"WING-SPAR-FIT-L": ("WING_SPAR_FITTING", "wing spar fitting", "57"),
                    "HYD-PUMP-1": ("HYDRAULIC_PUMP", "hydraulic pump", "29"),
                    "ENG1-GBOX": ("GEARBOX", "gearbox", "72")}
DISPLAY = {"WING_SPAR_FITTING": "Left wing spar fitting", "HYDRAULIC_PUMP": "Hydraulic pump 1",
           "GEARBOX": "Engine 1 accessory gearbox"}
MODELLED = {"WING_SPAR_FITTING"}
A_INIT_MM, A_START_MM = 2.0, 5.0


@dataclass(frozen=True)
class ComponentInfo:
    component_id: str
    aircraft_id: str
    component_type: str
    label: str
    part_number: str
    msn: int
    mods: tuple[str, ...]
    ata: str
    cycles_base: int


def aircraft_ids(n: int = 4) -> list[str]:
    return [f"AC-{i:03d}" for i in range(1, n + 1)]


def aircraft_info(aircraft_id: str) -> dict:
    n = int(aircraft_id.split("-")[1])
    return {"aircraft_id": aircraft_id, "msn": 1000 + n, "type": "SYN-200",
            "mods": ["MOD-5521"] if n == 3 else []}


def component_info(component_id: str) -> ComponentInfo:
    for suffix, (ctype, label, ata) in COMPONENT_SUFFIX.items():
        if component_id.endswith(suffix):
            ac = component_id[: -len(suffix) - 1]
            info = aircraft_info(ac)
            n = int(ac.split("-")[1])
            pn = {"WING_SPAR_FITTING": "SPAR-FIT-7002" if n == 4 else "SPAR-FIT-7001",
                  "HYDRAULIC_PUMP": "HYD-PMP-3100", "GEARBOX": "GBX-ACC-900"}[ctype]
            base = int(float(P.rom_life(A_INIT_MM, P.SIGMA_REF) - P.rom_life(A_START_MM, P.SIGMA_REF))) + 25 * n
            return ComponentInfo(component_id, ac, ctype, label, pn, info["msn"], tuple(info["mods"]), ata,
                                 base if ctype in MODELLED else 0)
    raise KeyError(f"unknown component {component_id!r}")


def all_components(n_aircraft: int = 4) -> list[ComponentInfo]:
    return [component_info(f"{ac}-{suffix}") for ac in aircraft_ids(n_aircraft) for suffix in COMPONENT_SUFFIX]

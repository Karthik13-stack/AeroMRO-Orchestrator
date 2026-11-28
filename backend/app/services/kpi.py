"""KPI computation (formulas documented in KPI_FORMULAS.md; illustrative counterfactuals, not measurements)."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any

DEFAULT_PARAMS: dict[str, tuple[float, str, str]] = {
    "aog_cost_per_hour": (15000.0, "USD/h", "Cost of one hour of unplanned Aircraft-On-Ground"),
    "unplanned_aog_hours": (96.0, "h", "Typical duration of an unplanned AOG event for this failure class"),
    "p_aog_advisory": (0.15, "prob", "Probability the issue becomes AOG if ignored (ADVISORY)"),
    "p_aog_caution": (0.40, "prob", "Probability the issue becomes AOG if ignored (CAUTION)"),
    "p_aog_warning": (0.75, "prob", "Probability the issue becomes AOG if ignored (WARNING)"),
    "labour_rate": (95.0, "USD/h", "Planned maintenance labour rate"),
    "parts_cost_per_ticket": (4200.0, "USD", "Average parts cost per work ticket"),
    "flight_hours_per_day": (8.0, "FH/day", "Average utilisation"),
    "cycles_per_day": (4.0, "FC/day", "Average flight cycles per day"),
}
PROB_KEYS = ("p_aog_advisory", "p_aog_caution", "p_aog_warning")


def validate_param(name: str, value: Any) -> float:
    if name not in DEFAULT_PARAMS:
        raise ValueError(f"unknown parameter {name!r}")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < 0:
        raise ValueError(f"{name} must be >= 0")
    if name in PROB_KEYS and value > 1:
        raise ValueError(f"{name} is a probability and must be <= 1")
    return float(value)


def _hours(slot: dict | None) -> float:
    if not slot:
        return 8.0
    a = datetime.fromisoformat(slot["start"].replace("Z", "+00:00"))
    b = datetime.fromisoformat(slot["end"].replace("Z", "+00:00"))
    return (b - a).total_seconds() / 3600.0


def compute_kpis(ticketed: list[dict[str, Any]], params: dict[str, float]) -> dict[str, Any]:
    """``ticketed``: payload dicts of proposals that reached a work ticket."""
    p_by_sev = {"ADVISORY": params["p_aog_advisory"], "CAUTION": params["p_aog_caution"], "WARNING": params["p_aog_warning"]}
    events = aog_hours = planned_cost = 0.0
    rows = []
    for p in ticketed:
        pi = p_by_sev[p["severity"]]
        ph = _hours(p.get("slot"))
        n_tech = max(len(p.get("technicians", [])), 0)
        avoided_h = pi * max(0.0, params["unplanned_aog_hours"] - ph)
        cost = ph * n_tech * params["labour_rate"] + params["parts_cost_per_ticket"]
        events += pi
        aog_hours += avoided_h
        planned_cost += cost
        rows.append({"proposal_id": p["proposal_id"], "severity": p["severity"], "p": pi, "planned_hours": ph,
                     "technicians": n_tech, "aog_hours_avoided": avoided_h, "planned_cost": cost})
    gross = aog_hours * params["aog_cost_per_hour"]
    cost_saved = gross - planned_cost
    fh_saved = aog_hours * params["flight_hours_per_day"] / 24.0
    return {"tickets": len(ticketed), "aog_events_avoided": events, "aog_hours_avoided": aog_hours,
            "gross_aog_cost_avoided": gross, "planned_cost": planned_cost, "cost_saved": cost_saved,
            "flight_hours_saved": fh_saved, "cost_saved_per_flight_hour_saved": (cost_saved / fh_saved) if fh_saved > 0 else 0.0,
            "rows": rows, "params": params, "illustrative": True}

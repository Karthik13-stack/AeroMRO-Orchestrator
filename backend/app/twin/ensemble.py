"""PINN ensemble: remaining-useful-life estimation with uncertainty, OOD fallback and plot-ready curves."""
from __future__ import annotations

import hashlib
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import torch

from ..core.schemas import FatigueCurve, RULEstimate
from . import paris as P
from .pinn import ParisPINN, refine_member

N_DRAWS = 200
TAU_GRID = np.linspace(0.0, 1.6, 321)
POLICY_NO_MODEL_CYCLES = 500.0
MEMBER_DISAGREE = 0.15
ROM_RATIO_BOUNDS = (0.6, 1.4)
MAX_NO_CROSS = 0.05


@dataclass
class TwinResult:
    rul: RULEstimate
    curve: Optional[FatigueCurve]


def policy_rul(component_id: str, cycles: float = POLICY_NO_MODEL_CYCLES) -> RULEstimate:
    """Components without a physics model get a conservative fixed-interval inspection policy."""
    return RULEstimate(
        component_id=component_id, p50_cycles=cycles, p05_cycles=cycles, damage_index=0.0, model_version="none",
        ood_flag=True, ood_reasons=["no physics model for this component type"],
        conservative_recommendation=f"No validated physics model: inspect within {int(cycles)} cycles (policy).")


def state_hash(members: list[ParisPINN]) -> str:
    h = hashlib.sha256()
    for m in members:
        buf = io.BytesIO()
        torch.save({k: v.detach().cpu() for k, v in m.state_dict().items()}, buf)
        h.update(buf.getvalue())
    return h.hexdigest()


def save_ensemble(members: list[ParisPINN], weights_dir: Path, meta: dict | None = None) -> str:
    weights_dir = Path(weights_dir)
    weights_dir.mkdir(parents=True, exist_ok=True)
    version = f"paris-pinn-ens{len(members)}-{state_hash(members)[:8]}"
    path = weights_dir / f"{version}.pt"
    torch.save({"members": [m.state_dict() for m in members], "meta": meta or {}, "version": version}, path)
    (weights_dir / "LATEST.json").write_text(json.dumps({"version": version, "file": path.name}), encoding="utf-8")
    return version


def load_latest(weights_dir: Path) -> "TwinModel":
    weights_dir = Path(weights_dir)
    ptr = weights_dir / "LATEST.json"
    if not ptr.exists():
        raise FileNotFoundError(
            f"No digital-twin weights found in {weights_dir}. Train them with: python -m app.cli init "
            "(or python -m app.twin.train).")
    info = json.loads(ptr.read_text(encoding="utf-8"))
    blob = torch.load(weights_dir / info["file"], weights_only=False, map_location="cpu")
    members = []
    for sd in blob["members"]:
        m = ParisPINN()
        m.load_state_dict(sd)
        m.eval()
        members.append(m)
    return TwinModel(members, blob["version"])


class TwinModel:
    def __init__(self, members: list[ParisPINN], version: str, refine_steps: int = 120):
        if not members:
            raise ValueError("ensemble needs at least one member")
        self.members, self.version, self.refine_steps = members, version, refine_steps

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _predict(model: ParisPINN, tau: np.ndarray, s: np.ndarray, l0: np.ndarray, c: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            t = lambda a: torch.as_tensor(np.asarray(a), dtype=torch.float32)  # noqa: E731
            return model(t(tau), t(s), t(l0), t(c)).numpy().astype(float)

    @staticmethod
    def _crossing_tau(l_grid: np.ndarray) -> np.ndarray:
        """First tau at which l >= L_CRIT (linear interpolation); NaN if never. l_grid: (D, G)."""
        above = l_grid >= P.L_CRIT
        first = np.argmax(above, axis=1)
        has = above.any(axis=1)
        out = np.full(l_grid.shape[0], np.nan)
        for i in np.nonzero(has)[0]:
            j = first[i]
            if j == 0:
                out[i] = 0.0
                continue
            l1, l2 = l_grid[i, j - 1], l_grid[i, j]
            f = (P.L_CRIT - l1) / (l2 - l1) if l2 != l1 else 1.0
            out[i] = TAU_GRID[j - 1] + f * (TAU_GRID[j] - TAU_GRID[j - 1])
        return out

    # ----------------------------------------------------------------- estimate
    def estimate(self, component_id: str, *, a_init_mm: float, cycles_now: float, stress_nominal: float = P.SIGMA_REF,
                 strain_ratio: float = 1.0, measured_mm: Optional[float] = None, seed: int = 0,
                 refine: bool = True) -> TwinResult:
        for name, v in (("a_init_mm", a_init_mm), ("cycles_now", cycles_now), ("stress_nominal", stress_nominal),
                        ("strain_ratio", strain_ratio)):
            if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                raise ValueError(f"{name} must be a finite non-negative number, got {v!r}")
        if measured_mm is not None and (not math.isfinite(measured_mm) or measured_mm <= 0):
            raise ValueError(f"measured_mm must be a finite positive number, got {measured_mm!r}")
        if a_init_mm <= 0 or stress_nominal <= 0 or strain_ratio <= 0:
            raise ValueError("a_init_mm, stress_nominal and strain_ratio must be > 0")

        s_cur = stress_nominal * max(strain_ratio, 1.0)
        a_now = float(measured_mm) if measured_mm is not None else P.rom_crack_after(a_init_mm, cycles_now, stress_nominal)

        if a_now >= P.A_CRIT * 1e3:
            rul = RULEstimate(
                component_id=component_id, p50_cycles=0.0, p05_cycles=0.0, damage_index=1.0, model_version=self.version,
                ood_flag=True, ood_reasons=["crack already at or beyond critical size"], cycles_now=cycles_now,
                crack_mm_now=min(a_now, 1e3),
                conservative_recommendation="Crack at/over critical size: remove from service and inspect immediately.")
            return TwinResult(rul, None)

        reasons: list[str] = []
        if not (P.S_LO <= s_cur <= P.S_HI):
            reasons.append(f"stress {s_cur:.0f} MPa outside training envelope [{P.S_LO:.0f}, {P.S_HI:.0f}]")
        if not (P.A_LO_MM <= a_now <= P.A_HI_MM):
            reasons.append(f"crack {a_now:.2f} mm outside training envelope [{P.A_LO_MM}, {P.A_HI_MM}] mm")
        rom_n = float(P.rom_life(a_now, s_cur))
        if reasons:
            return self._fallback(component_id, a_now, s_cur, rom_n, cycles_now, reasons, stress_nominal)

        rng = np.random.default_rng(seed)
        sig_l = 0.03 if measured_mm is not None else 0.12
        l_d = np.clip(math.log(a_now) + sig_l * rng.standard_normal(N_DRAWS), P.L_MIN, math.log(P.A_HI_MM))
        s_d = np.clip(s_cur * (1 + 0.03 * rng.standard_normal(N_DRAWS)), P.S_LO, P.S_HI)
        c_d = np.clip(P.C_STD * rng.standard_normal(N_DRAWS), -P.C_CLIP, P.C_CLIP)  # shared across members (CRN)
        T_d = np.asarray(P.rom_life(np.exp(l_d), s_d, c_d))

        members = self.members
        if refine and self.refine_steps > 0:
            members = [refine_member(m, s_cur, math.log(a_now), steps=self.refine_steps, seed=seed * 7919 + i)
                       for i, m in enumerate(self.members)]

        G = len(TAU_GRID)
        tau = np.tile(TAU_GRID, N_DRAWS)
        rep = lambda a: np.repeat(a, G)  # noqa: E731
        n_samples, member_medians = [], []
        for m in members:
            lg = self._predict(m, tau, rep(s_d), rep(l_d), rep(c_d)).reshape(N_DRAWS, G)
            tc = self._crossing_tau(lg)
            nc = tc * T_d
            n_samples.append(nc)
            member_medians.append(np.nanmedian(nc) if np.isfinite(nc).any() else np.nan)
        pooled = np.concatenate(n_samples)
        frac_nan = float(np.isnan(pooled).mean())
        if frac_nan > MAX_NO_CROSS:
            reasons.append(f"{frac_nan:.0%} of samples never reached the critical size")
        if not np.isfinite(pooled).any():
            return self._fallback(component_id, a_now, s_cur, rom_n, cycles_now, reasons or ["no valid PINN samples"], stress_nominal)
        p50 = float(np.nanmedian(pooled))
        p05 = float(min(np.nanpercentile(pooled, 5), p50))
        mm = np.array(member_medians)
        if np.isnan(mm).any() or (np.max(np.abs(mm - p50)) / max(p50, 1e-9) > MEMBER_DISAGREE):
            reasons.append("ensemble members disagree by more than 15%")
        if rom_n > 0 and not (ROM_RATIO_BOUNDS[0] <= p50 / rom_n <= ROM_RATIO_BOUNDS[1]):
            reasons.append("PINN median inconsistent with the reduced-order model")
        if reasons:
            return self._fallback(component_id, a_now, s_cur, rom_n, cycles_now, reasons, stress_nominal)

        curve = self._curve(component_id, members, a_now, s_cur, stress_nominal, cycles_now, p50, l_d, s_d, c_d, T_d)
        rul = RULEstimate(component_id=component_id, p50_cycles=p50, p05_cycles=p05,
                          damage_index=float(np.clip(P.damage_from_l(math.log(a_now)), 0, 1.5)),
                          model_version=self.version, ood_flag=False, cycles_now=cycles_now, crack_mm_now=a_now)
        return TwinResult(rul, curve)

    # ----------------------------------------------------------------- curve
    def _curve(self, cid, members, a_now, s_cur, s_nom, cycles_now, p50, l_d, s_d, c_d, T_d) -> FatigueCurve:
        horizon = 1.25 * p50
        deltas = np.linspace(0.0, horizon, 40)
        dam = []
        for m in members:
            tau = (deltas[None, :] / T_d[:, None]).reshape(-1)
            rep = lambda a: np.repeat(a, len(deltas))  # noqa: E731
            lg = self._predict(m, tau, rep(s_d), rep(l_d), rep(c_d)).reshape(N_DRAWS, len(deltas))
            dam.append(P.damage_from_l(lg))
        D = np.concatenate(dam, axis=0)
        lo, mid, hi = (np.maximum.accumulate(np.clip(np.percentile(D, q, axis=0), 0, 2.0)) for q in (5, 50, 95))
        span = min(cycles_now, 0.5 * p50)
        back = np.linspace(span, 0.0, 16)
        hist_a = P.rom_crack_back(a_now, back, s_nom)
        hist_d = np.minimum.accumulate(np.clip(P.damage_from_l(np.log(hist_a)), 0, 2.0)[::-1])[::-1]
        hist_d[-1] = float(P.damage_from_l(math.log(a_now)))
        cyc = list(cycles_now - back) + list(cycles_now + deltas[1:])
        d50 = list(hist_d) + list(mid[1:])
        dlo = list(hist_d) + list(lo[1:])
        dhi = list(hist_d) + list(hi[1:])
        return FatigueCurve(component_id=cid, cycles=[float(x) for x in cyc], damage_p50=[float(x) for x in d50],
                            damage_lo=[float(x) for x in dlo], damage_hi=[float(x) for x in dhi], threshold=1.0,
                            current_cycle=float(cycles_now), reconstructed_until=float(cycles_now), fallback=False)

    # --------------------------------------------------------------- fallback
    def _fallback(self, cid, a_now, s_cur, rom_n, cycles_now, reasons, s_nom=P.SIGMA_REF) -> TwinResult:
        p05, p50 = 0.25 * rom_n, 0.5 * rom_n
        rec = (f"Model outside its validated envelope ({'; '.join(reasons)}). "
               f"Conservative recommendation: inspect within {int(round(p05))} cycles.")
        rul = RULEstimate(component_id=cid, p50_cycles=p50, p05_cycles=p05,
                          damage_index=float(np.clip(P.damage_from_l(math.log(max(a_now, 1e-3))), 0, 1.5)),
                          model_version=self.version, ood_flag=True, ood_reasons=reasons,
                          conservative_recommendation=rec, cycles_now=cycles_now, crack_mm_now=a_now)
        horizon = max(1.25 * rom_n, 1.0)
        deltas = np.linspace(0, horizon, 40)

        def dmg(c: float) -> np.ndarray:
            a = np.array([P.rom_crack_after(a_now, d, s_cur, c) for d in deltas])
            return np.clip(P.damage_from_l(np.log(np.maximum(a, 1e-3))), 0, 2.0)

        mid, lo, hi = dmg(0.0), dmg(-0.4), dmg(0.4)
        back = np.linspace(min(cycles_now, 0.5 * rom_n), 0.0, 8)
        hist = np.clip(P.damage_from_l(np.log(P.rom_crack_back(a_now, back, s_nom))), 0, 2.0)
        hist = np.minimum.accumulate(hist[::-1])[::-1]
        hist[-1] = float(P.damage_from_l(math.log(max(a_now, 1e-3))))
        curve = FatigueCurve(
            component_id=cid, cycles=[float(x) for x in list(cycles_now - back) + list(cycles_now + deltas[1:])],
            damage_p50=[float(x) for x in list(hist) + list(mid[1:])],
            damage_lo=[float(x) for x in list(hist) + list(lo[1:])],
            damage_hi=[float(x) for x in list(hist) + list(hi[1:])], threshold=1.0,
            current_cycle=float(cycles_now), reconstructed_until=float(cycles_now), fallback=True)
        return TwinResult(rul, curve)

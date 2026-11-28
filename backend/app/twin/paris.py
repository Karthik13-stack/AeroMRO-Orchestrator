"""Paris-law crack growth: reduced-order model (ROM) and geometry-corrected "truth".

da/dN = C (dK)^m,  dK = dSigma * Y(a) * sqrt(pi a).   Units: a [m], stress [MPa], dK [MPa sqrt(m)].
The ROM uses a constant geometry factor Y0 (closed form, optimistic); "truth" uses
Y(a) = 1.12 sqrt(sec(pi a / 2W)) for a finite-width plate. SYNTHETIC parameters, not real material data.
"""
from __future__ import annotations

import math

import numpy as np

C0 = 7.5e-11
M = 3.0
A_CRIT = 0.015           # m (15 mm)
W_HALF = 0.04            # m (plate half-width)
Y0 = 1.12
SIGMA_REF = 120.0        # MPa
L_CRIT = math.log(15.0)  # state l = ln(a / 1 mm)
L_CAP = math.log(30.0)   # clamp: avoids the secant singularity at a = W
L_MIN = math.log(0.5)
S_LO, S_HI = 90.0, 160.0
A_LO_MM, A_HI_MM = 0.5, 10.0
C_CLIP = 0.6
C_STD = 0.2
EXP = 1.0 - M / 2.0


def y_geom(a_m: np.ndarray | float) -> np.ndarray | float:
    x = np.pi * np.asarray(a_m) / (2.0 * W_HALF)
    return Y0 * np.sqrt(1.0 / np.cos(x))


def rate_l(l: np.ndarray | float, s: np.ndarray | float, c: np.ndarray | float) -> np.ndarray | float:
    """d l / d N for the geometry-corrected ODE (state AND argument clamped at L_CAP)."""
    l = np.minimum(l, L_CAP)
    a = 1e-3 * np.exp(l)
    dk = s * y_geom(a) * np.sqrt(np.pi * a)
    return C0 * np.exp(c) * dk ** M / a


def rom_k(s: np.ndarray | float, c: np.ndarray | float = 0.0) -> np.ndarray | float:
    return C0 * np.exp(c) * (s * Y0 * math.sqrt(math.pi)) ** M


def rom_life(a0_mm: np.ndarray | float, s: np.ndarray | float, c: np.ndarray | float = 0.0,
             a_crit: float = A_CRIT) -> np.ndarray | float:
    """Closed-form remaining cycles from crack a0 to a_crit with constant Y0 (0 if already critical)."""
    a0 = np.asarray(a0_mm, dtype=float) * 1e-3
    n = (a0 ** EXP - a_crit ** EXP) / ((M / 2.0 - 1.0) * rom_k(s, c))
    return np.maximum(n, 0.0)


def rom_crack_after(a0_mm: float, cycles: float, s: float, c: float = 0.0) -> float:
    """Crack size [mm] after ``cycles`` of ROM growth from a0 (a^EXP decreases linearly; v <= 0 = unbounded, capped 1e3 mm)."""
    v = (a0_mm * 1e-3) ** EXP - (M / 2.0 - 1.0) * rom_k(s, c) * cycles
    if v <= 0:
        return 1e3
    return float(v ** (1.0 / EXP) * 1e3)


def rom_crack_back(a_now_mm: float, cycles_back: np.ndarray, s: float) -> np.ndarray:
    """Reconstruct crack size [mm] ``cycles_back`` cycles ago (ROM run backwards from a_now)."""
    a = a_now_mm * 1e-3
    v = a ** EXP + (M / 2.0 - 1.0) * rom_k(s) * np.asarray(cycles_back)
    return (v ** (1.0 / EXP)) * 1e3


def truth_life(a0_mm: np.ndarray | float, s: np.ndarray | float, c: np.ndarray | float = 0.0,
               n: int = 801) -> np.ndarray:
    """Remaining cycles under the geometry-corrected ODE: integral of dl / rate(l) (Simpson)."""
    a0_mm, s, c = np.broadcast_arrays(np.asarray(a0_mm, float), np.asarray(s, float), np.asarray(c, float))
    l0 = np.log(a0_mm)
    out = np.zeros(l0.shape)
    live = l0 < L_CRIT
    if not live.any():
        return out
    t = np.linspace(0.0, 1.0, n)
    ls = l0[live, None] + (L_CRIT - l0[live, None]) * t[None, :]
    f = 1.0 / rate_l(ls, s[live, None], c[live, None])
    h = (L_CRIT - l0[live]) / (n - 1)
    w = np.ones(n)
    w[1:-1:2] = 4
    w[2:-1:2] = 2
    out[live] = h * (f * w[None, :]).sum(axis=1) / 3.0
    return out


def truth_trajectory_tau(l0: np.ndarray, s: np.ndarray, c: np.ndarray, taus: np.ndarray) -> np.ndarray:
    """RK4 of dl/dtau = T * rate(l), tau = N / T_rom. Returns (n_traj, len(taus)). Vectorised over trajectories."""
    T = rom_life(np.exp(l0), s, c)
    l = np.minimum(np.asarray(l0, float).copy(), L_CAP)
    out = np.empty((len(l), len(taus)))
    out[:, 0] = l
    for i in range(1, len(taus)):
        h = taus[i] - taus[i - 1]
        f = lambda x: T * rate_l(np.minimum(x, L_CAP), s, c)  # noqa: E731
        k1 = f(l)
        k2 = f(l + 0.5 * h * k1)
        k3 = f(l + 0.5 * h * k2)
        k4 = f(l + h * k3)
        l = np.minimum(l + h / 6.0 * (k1 + 2 * k2 + 2 * k3 + k4), L_CAP)
        out[:, i] = l
    return out


def damage_from_l(l: np.ndarray | float) -> np.ndarray | float:
    """Damage index: 0 at the smallest detectable crack (0.5 mm), 1.0 at the critical size (15 mm)."""
    return (np.asarray(l) - L_MIN) / (L_CRIT - L_MIN)

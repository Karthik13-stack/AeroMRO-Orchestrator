"""Noise filtering: vectorised NaN-aware Hampel filter and a quality gate."""
from __future__ import annotations

from typing import Optional

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

HALF = 3
NSIGMA = 3.0
K_MAD = 1.4826
MIN_GOOD_FRACTION = 0.70
GLOBAL_NSIGMA = 5.0


def _row_nanmedian(a: np.ndarray) -> np.ndarray:
    """Median over the last axis ignoring NaN, via sort (much faster than np.nanmedian)."""
    s = np.sort(a, axis=-1)  # NaN sorts last
    k = np.sum(~np.isnan(a), axis=-1)
    lo = np.take_along_axis(s, np.clip((k - 1) // 2, 0, a.shape[-1] - 1)[..., None], axis=-1)[..., 0]
    hi = np.take_along_axis(s, np.clip(k // 2, 0, a.shape[-1] - 1)[..., None], axis=-1)[..., 0]
    out = (lo + hi) / 2.0
    return np.where(k == 0, np.nan, out)


def hampel(x: np.ndarray, half: int = HALF, nsigma: float = NSIGMA) -> np.ndarray:
    """Replace outliers by the local median. ``x`` is (n,) or (m, n); NaN samples are ignored and kept NaN."""
    arr = np.atleast_2d(np.asarray(x, dtype=float))
    padded = np.pad(arr, ((0, 0), (half, half)), constant_values=np.nan)
    win = sliding_window_view(padded, 2 * half + 1, axis=1)  # (m, n, w)
    med = _row_nanmedian(win)
    mad = _row_nanmedian(np.abs(win - med[..., None]))
    scale = np.maximum(K_MAD * mad, 1e-12 * np.maximum(np.abs(med), 1.0))
    outlier = np.abs(arr - med) > nsigma * scale
    out = np.where(outlier & ~np.isnan(arr), med, arr)
    return out[0] if np.ndim(x) == 1 else out


def hampel_loop(x: np.ndarray, half: int = HALF, nsigma: float = NSIGMA) -> np.ndarray:
    """Slow reference implementation (used only to test the vectorised one)."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    out = x.copy()
    for i in range(n):
        if np.isnan(x[i]):
            continue
        seg = x[max(0, i - half): i + half + 1]
        seg = seg[~np.isnan(seg)]
        med = np.median(seg)
        mad = np.median(np.abs(seg - med))
        scale = max(K_MAD * mad, 1e-12 * max(abs(med), 1.0))
        if abs(x[i] - med) > nsigma * scale:
            out[i] = med
    return out


def clean_window_mean(values: np.ndarray, good: np.ndarray) -> Optional[float]:
    """Quality gate + Hampel + mean. Returns None if the window is rejected (<70 % good samples)."""
    values = np.asarray(values, dtype=float)
    ok = np.asarray(good, dtype=bool) & np.isfinite(values)
    if ok.mean() < MIN_GOOD_FRACTION:
        return None
    x = np.where(ok, values, np.nan)
    h = hampel(x)
    # second stage: window-global MAD clip catches spike clusters that defeat the local 7-sample filter
    med = np.nanmedian(h)
    mad = np.nanmedian(np.abs(h - med))
    scale = max(K_MAD * mad, 1e-12 * max(abs(med), 1.0))
    h = np.where(np.abs(h - med) > GLOBAL_NSIGMA * scale, med, h)
    m = np.nanmean(h)
    return float(m) if np.isfinite(m) else None

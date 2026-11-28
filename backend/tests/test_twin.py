import math
from pathlib import Path

import numpy as np
import pytest

from app.twin import paris as P
from app.twin.ensemble import TwinModel, load_latest, policy_rul, save_ensemble
from app.twin.pinn import ParisPINN, make_dataset, train_member
from app.twin.train import ensure_weights

WEIGHTS = Path(__file__).resolve().parents[2] / "data" / "weights"


@pytest.fixture(scope="session")
def twin() -> TwinModel:
    return ensure_weights(WEIGHTS)


def cycles_for(a_init, a_now, s=P.SIGMA_REF):
    return float(P.rom_life(a_init, s) - P.rom_life(a_now, s))


def est(twin, a_now=5.0, ratio=1.0, nominal=120.0, measured=None, seed=0, refine=True):
    return twin.estimate("C-1", a_init_mm=2.0, cycles_now=cycles_for(2.0, a_now, nominal), stress_nominal=nominal,
                         strain_ratio=ratio, measured_mm=measured, seed=seed, refine=refine)


# ------------------------------------------------------------------ physics
def test_rom_closed_form_matches_numeric_integration():
    for a0, s in [(2.0, 100.0), (5.0, 120.0), (8.0, 150.0)]:
        l = np.linspace(math.log(a0), P.L_CRIT, 20001)
        a = 1e-3 * np.exp(l)
        rate = P.C0 * (s * P.Y0 * np.sqrt(np.pi * a)) ** P.M / a
        numeric = np.trapezoid(1.0 / rate, l)
        assert P.rom_life(a0, s) == pytest.approx(numeric, rel=1e-4)


def test_rom_crack_roundtrip():
    n = float(P.rom_life(3.0, 120) - P.rom_life(6.0, 120))
    assert P.rom_crack_after(3.0, n, 120) == pytest.approx(6.0, rel=1e-6)


def test_truth_life_decreases_with_stress_and_rom_is_optimistic():
    lives = [float(P.truth_life(5.0, s)) for s in (90, 110, 130, 160)]
    assert lives == sorted(lives, reverse=True)
    for s in (90, 120, 160):
        assert float(P.rom_life(5.0, s)) > float(P.truth_life(5.0, s))


def test_truth_trajectory_matches_truth_life():
    l0 = np.array([math.log(4.0)])
    s, c = np.array([120.0]), np.array([0.1])
    taus = np.linspace(0, 1.5, 601)
    tr = P.truth_trajectory_tau(l0, s, c, taus)[0]
    tc = taus[np.argmax(tr >= P.L_CRIT)]
    expect = float(P.truth_life(4.0, 120.0, 0.1)) / float(P.rom_life(4.0, 120.0, 0.1))
    assert tc == pytest.approx(expect, abs=0.01)
    assert np.isfinite(tr).all()


def test_dataset_respects_hull():
    d = make_dataset(50, 1)
    assert d["s"].min() >= P.S_LO and d["s"].max() <= P.S_HI
    assert d["l"].max() < math.log(1.3 * 15) + 0.1


# ------------------------------------------------------------------ estimates
@pytest.mark.parametrize("a,r", [(2.0, 1.0), (5.0, 1.0), (5.0, 1.2), (8.0, 1.1)])
def test_p05_le_p50(twin, a, r):
    res = est(twin, a, r).rul
    assert res.p05_cycles <= res.p50_cycles
    assert not res.ood_flag and res.p50_cycles > 0


def test_central_estimate_close_to_truth_and_beats_rom(twin):
    errs_pinn, errs_rom = [], []
    for a, r in [(3.0, 1.0), (5.0, 1.0), (5.0, 1.2), (7.0, 1.1)]:
        s = 120.0 * max(r, 1.0)
        truth = float(P.truth_life(a, s))
        res = est(twin, a, r, measured=a, seed=1).rul
        errs_pinn.append(abs(res.p50_cycles - truth) / truth)
        errs_rom.append(abs(float(P.rom_life(a, s)) - truth) / truth)
    assert max(errs_pinn) < 0.10, errs_pinn
    assert np.mean(errs_pinn) < np.mean(errs_rom)


def test_p05_coverage_against_truth_from_the_prior(twin):
    rng = np.random.default_rng(123)
    hits, n = 0, 60
    for i in range(n):
        a_est = rng.uniform(2.0, 8.0)
        ratio = rng.uniform(1.0, 1.25)
        s_cur = 120.0 * ratio
        a_true = float(np.clip(a_est * math.exp(0.12 * rng.standard_normal()), 0.6, 9.5))
        s_true = float(np.clip(s_cur * (1 + 0.03 * rng.standard_normal()), P.S_LO, P.S_HI))
        c_true = float(np.clip(0.2 * rng.standard_normal(), -0.6, 0.6))
        truth = float(P.truth_life(a_true, s_true, c_true))
        res = twin.estimate("C", a_init_mm=2.0, cycles_now=cycles_for(2.0, a_est), strain_ratio=ratio, seed=i,
                            measured_mm=None, refine=False).rul
        hits += truth >= res.p05_cycles
    assert hits / n >= 0.85, f"coverage {hits}/{n}"


def test_measured_crack_tightens_uncertainty(twin):
    a = est(twin, 5.0, 1.1).rul
    b = est(twin, 5.0, 1.1, measured=5.0).rul
    assert (b.p50_cycles - b.p05_cycles) / b.p50_cycles < (a.p50_cycles - a.p05_cycles) / a.p50_cycles


@pytest.mark.parametrize("kw", [dict(ratio=2.6), dict(nominal=20.0), dict(measured=12.0)])
def test_ood_inputs_flagged_and_conservative(twin, kw):
    r = est(twin, **kw)
    rul = r.rul
    assert rul.ood_flag and rul.conservative_recommendation and "inspect within" in rul.conservative_recommendation
    # the reason must name the actual envelope violation (not just some downstream consistency check)
    expected_word = "crack" if "measured" in kw else "stress"
    assert any(expected_word in reason for reason in rul.ood_reasons), rul.ood_reasons
    a_now = kw.get("measured", 5.0)
    s_cur = kw.get("nominal", 120.0) * max(kw.get("ratio", 1.0), 1.0)
    rom = float(P.rom_life(a_now, s_cur))
    assert rul.p05_cycles == pytest.approx(0.25 * rom, rel=1e-6)
    assert rul.p50_cycles == pytest.approx(0.5 * rom, rel=1e-6)
    assert r.curve is not None and r.curve.fallback


def test_boundary_stress_not_flagged(twin):
    assert not est(twin, 5.0, nominal=150.0).rul.ood_flag


def test_already_critical_gives_zero(twin):
    r = twin.estimate("C", a_init_mm=2.0, cycles_now=0, measured_mm=16.0)
    assert r.rul.p50_cycles == 0 and r.rul.p05_cycles == 0


@pytest.mark.parametrize("bad", [float("nan"), -1.0, float("inf")])
def test_invalid_input_raises(twin, bad):
    for field in ("cycles_now", "stress_nominal", "strain_ratio", "a_init_mm"):
        kw = dict(a_init_mm=2.0, cycles_now=1000.0, stress_nominal=120.0, strain_ratio=1.0)
        kw[field] = bad
        with pytest.raises(ValueError):
            twin.estimate("C", **kw)
    with pytest.raises(ValueError):
        twin.estimate("C", a_init_mm=2.0, cycles_now=1.0, measured_mm=float("nan"))


def test_curve_is_plot_ready(twin):
    r = est(twin, 5.0, 1.1)
    c = r.curve
    assert c is not None and c.threshold == 1.0
    assert len(c.cycles) == len(c.damage_p50) == len(c.damage_lo) == len(c.damage_hi)
    assert all(np.diff(c.cycles) > 0)
    assert all(np.diff(c.damage_p50) >= -1e-9)
    assert all(l <= m + 1e-9 <= h + 2e-9 for l, m, h in zip(c.damage_lo, c.damage_p50, c.damage_hi))
    assert c.cycles[0] < c.current_cycle < c.cycles[-1]
    # p50 line crosses the threshold near the p50 RUL
    cross = next(x for x, d in zip(c.cycles, c.damage_p50) if d >= 1.0)
    assert cross - c.current_cycle == pytest.approx(r.rul.p50_cycles, rel=0.1)


def test_determinism(twin):
    a, b = est(twin, 5.0, 1.1, seed=3).rul, est(twin, 5.0, 1.1, seed=3).rul
    assert a == b


def test_no_model_policy():
    r = policy_rul("HYD")
    assert r.p50_cycles == r.p05_cycles == 500 and r.damage_index == 0 and r.model_version == "none" and r.ood_flag


# ------------------------------------------------------------- persistence
def test_train_save_load_roundtrip_and_missing_file(tmp_path):
    data = make_dataset(20, 0)
    members = [train_member(data, i, steps=15) for i in range(2)]
    v = save_ensemble(members, tmp_path)
    assert v.startswith("paris-pinn-ens2-") and len(v.split("-")[-1]) == 8
    t = load_latest(tmp_path)
    assert t.version == v and len(t.members) == 2
    import torch
    x = (torch.tensor([0.3]), torch.tensor([120.0]), torch.tensor([1.0]), torch.tensor([0.0]))
    assert float(members[0](*x)) == pytest.approx(float(t.members[0](*x)), abs=1e-6)
    with pytest.raises(FileNotFoundError, match="python -m app"):
        load_latest(tmp_path / "nope")

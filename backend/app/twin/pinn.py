"""Physics-informed network for the Paris-law ODE in the collapsed time axis tau = N / T_rom.

Input  x = [tau, (s - S_MID)/S_HALF, (l0 - 0.8)/1.5, c/0.6];  output l(tau) = l0 + net(x)
(the initial condition is a LOSS term, not hard-wired). l = ln(a / 1 mm).
Loss = 1.0 * data + 0.3 * physics + 1.0 * IC.
"""
from __future__ import annotations

import math

import numpy as np
import torch
from torch import nn

from . import paris as P

S_MID = 0.5 * (P.S_LO + P.S_HI)
S_HALF = 0.5 * (P.S_HI - P.S_LO)
TAU_MAX = 1.5
L_DATA_MAX = math.log(1.3 * 15.0)
W_NEAR_CRIT = 5.0
W_DATA, W_PHYS, W_IC = 1.0, 0.3, 1.0


class ParisPINN(nn.Module):
    def __init__(self, width: int = 64):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(4, width), nn.Tanh(), nn.Linear(width, width), nn.Tanh(),
                                 nn.Linear(width, width), nn.Tanh(), nn.Linear(width, 1))

    def forward(self, tau: torch.Tensor, s: torch.Tensor, l0: torch.Tensor, c: torch.Tensor) -> torch.Tensor:
        x = torch.stack([tau, (s - S_MID) / S_HALF, (l0 - 0.8) / 1.5, c / 0.6], dim=-1)
        return l0 + self.net(x).squeeze(-1)


# ---- torch versions of the physics -----------------------------------------------------------
def t_rate(l: torch.Tensor, s: torch.Tensor, c: torch.Tensor) -> torch.Tensor:
    l = torch.clamp(l, max=P.L_CAP)
    a = 1e-3 * torch.exp(l)
    y = P.Y0 * torch.sqrt(1.0 / torch.cos(math.pi * a / (2.0 * P.W_HALF)))
    dk = s * y * torch.sqrt(math.pi * a)
    return P.C0 * torch.exp(c) * dk ** P.M / a


def t_rom_life(l0: torch.Tensor, s: torch.Tensor, c: torch.Tensor) -> torch.Tensor:
    a0 = 1e-3 * torch.exp(l0)
    k = P.C0 * torch.exp(c) * (s * P.Y0 * math.sqrt(math.pi)) ** P.M
    return (a0 ** P.EXP - P.A_CRIT ** P.EXP) / ((P.M / 2.0 - 1.0) * k)


def physics_residual(model: ParisPINN, tau, s, l0, c) -> torch.Tensor:
    tau = tau.clone().requires_grad_(True)
    l = model(tau, s, l0, c)
    dl = torch.autograd.grad(l.sum(), tau, create_graph=True)[0]
    T = t_rom_life(l0, s, c)
    target = T * t_rate(l, s, c)
    res = (dl - target) / (1.0 + target.abs())
    mask = (l < P.L_CAP).float()
    return ((res ** 2) * mask).sum() / mask.sum().clamp(min=1.0)


def sample_hull(n: int, gen: torch.Generator) -> tuple[torch.Tensor, ...]:
    s = P.S_LO + (P.S_HI - P.S_LO) * torch.rand(n, generator=gen)
    l0 = P.L_MIN + (math.log(P.A_HI_MM) - P.L_MIN) * torch.rand(n, generator=gen)
    c = torch.clamp(P.C_STD * torch.randn(n, generator=gen), -P.C_CLIP, P.C_CLIP)
    tau = TAU_MAX * torch.rand(n, generator=gen)
    return tau, s, l0, c


def make_dataset(n_traj: int, seed: int, noise: float = 0.01) -> dict[str, np.ndarray]:
    """RK4 'truth' trajectories, every 10th of 600 steps over tau in [0, 1.5], with measurement noise."""
    rng = np.random.default_rng(seed)
    s = rng.uniform(P.S_LO, P.S_HI, n_traj)
    l0 = rng.uniform(P.L_MIN, math.log(P.A_HI_MM), n_traj)
    c = np.clip(rng.normal(0, P.C_STD, n_traj), -P.C_CLIP, P.C_CLIP)
    taus = np.linspace(0, TAU_MAX, 601)
    traj = P.truth_trajectory_tau(l0, s, c, taus)[:, ::10]
    tt = taus[::10]
    T_ = np.broadcast_to(tt, traj.shape)
    S_ = np.broadcast_to(s[:, None], traj.shape)
    L0_ = np.broadcast_to(l0[:, None], traj.shape)
    C_ = np.broadcast_to(c[:, None], traj.shape)
    keep = traj < L_DATA_MAX
    obs = traj + noise * rng.standard_normal(traj.shape)
    return {"tau": T_[keep], "s": S_[keep], "l0": L0_[keep], "c": C_[keep], "l": obs[keep]}


def train_member(data: dict[str, np.ndarray], seed: int, steps: int = 2500, lr: float = 3e-3,
                 batch: int = 1024, ic_batch: int = 256) -> ParisPINN:
    gen = torch.Generator().manual_seed(seed)
    torch.manual_seed(seed)
    model = ParisPINN()
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps, eta_min=0.02 * lr)
    # bootstrap resample of the data per member
    n = len(data["l"])
    idx = torch.randint(0, n, (n,), generator=gen).numpy()
    D = {k: torch.tensor(v[idx], dtype=torch.float32) for k, v in data.items()}
    w_all = torch.where(D["l"] > P.L_CRIT - 1.0, torch.tensor(W_NEAR_CRIT), torch.tensor(1.0))
    for _ in range(steps):
        opt.zero_grad()
        b = torch.randint(0, n, (batch,), generator=gen)
        pred = model(D["tau"][b], D["s"][b], D["l0"][b], D["c"][b])
        loss_data = (w_all[b] * (pred - D["l"][b]) ** 2).mean()
        tau, s, l0, c = sample_hull(batch, gen)
        loss_phys = physics_residual(model, tau, s, l0, c)
        _, s2, l02, c2 = sample_hull(ic_batch, gen)
        l_ic = model(torch.zeros(ic_batch), s2, l02, c2)
        loss_ic = ((l_ic - l02) ** 2).mean()
        loss = W_DATA * loss_data + W_PHYS * loss_phys + W_IC * loss_ic
        loss.backward()
        opt.step()
        sched.step()
    model.eval()
    return model


W_ANCHOR = 10.0


def refine_member(model: ParisPINN, s_op: float, l0_op: float, steps: int = 120, lr: float = 5e-4,
                  batch: int = 512, seed: int = 0) -> ParisPINN:
    """Fine-tune a COPY on physics + IC (no new data) around a component's operating point.

    Measured deviation from the brief: physics-only fine-tuning drifted the crossing time by 27-43 %, so a
    self-distillation anchor to the pre-trained network (weight 10) is added; with it the error is <= 2.1 %.
    """
    import copy
    base = copy.deepcopy(model).eval()
    m = copy.deepcopy(model)
    m.train()
    gen = torch.Generator().manual_seed(seed)
    opt = torch.optim.Adam(m.parameters(), lr=lr)
    for _ in range(steps):
        opt.zero_grad()
        tau = TAU_MAX * torch.rand(batch, generator=gen)
        s = torch.clamp(s_op * (1 + 0.05 * (2 * torch.rand(batch, generator=gen) - 1)), P.S_LO, P.S_HI)
        l0 = torch.clamp(l0_op + 0.2 * (2 * torch.rand(batch, generator=gen) - 1), P.L_MIN, math.log(P.A_HI_MM))
        c = torch.clamp(0.3 * (2 * torch.rand(batch, generator=gen) - 1), -P.C_CLIP, P.C_CLIP)
        phys = physics_residual(m, tau, s, l0, c)
        ic = ((m(torch.zeros(batch), s, l0, c) - l0) ** 2).mean()
        with torch.no_grad():
            target = base(tau, s, l0, c)
        anchor = ((m(tau, s, l0, c) - target) ** 2).mean()
        (W_PHYS * phys + W_IC * ic + W_ANCHOR * anchor).backward()
        opt.step()
    m.eval()
    return m

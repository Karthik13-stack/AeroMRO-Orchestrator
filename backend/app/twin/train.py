"""Train and save the PINN ensemble. Run: python -m app.twin.train [--weights-dir DIR] [--quick]"""
from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Callable, Optional

import torch

from .ensemble import TwinModel, load_latest, save_ensemble
from .pinn import make_dataset, train_member


def train_ensemble(weights_dir: Path, n_members: int = 5, steps: int = 2500, n_traj: int = 300, seed: int = 0,
                   progress: Optional[Callable[[str], None]] = None) -> TwinModel:
    torch.set_num_threads(1)
    say = progress or (lambda _m: None)
    data = make_dataset(n_traj, seed)
    members = []
    t0 = time.time()
    for i in range(n_members):
        members.append(train_member(data, seed * 1000 + i, steps=steps))
        say(f"  member {i + 1}/{n_members} trained ({time.time() - t0:.0f}s)")
    version = save_ensemble(members, weights_dir, {"seed": seed, "steps": steps, "n_traj": n_traj,
                                                   "train_seconds": round(time.time() - t0, 1)})
    return TwinModel(members, version)


def ensure_weights(weights_dir: Path, progress: Optional[Callable[[str], None]] = None) -> TwinModel:
    """Load weights if present; otherwise train (idempotent: never retrains when weights exist)."""
    try:
        return load_latest(weights_dir)
    except FileNotFoundError:
        return train_ensemble(weights_dir, progress=progress)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights-dir", default="data/weights")
    ap.add_argument("--members", type=int, default=5)
    ap.add_argument("--steps", type=int, default=2500)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    d = Path(a.weights_dir)
    if not a.force:
        try:
            print("weights already present:", load_latest(d).version)
            return
        except FileNotFoundError:
            pass
    m = train_ensemble(d, a.members, a.steps, progress=print)
    print("saved", m.version)


if __name__ == "__main__":
    main()

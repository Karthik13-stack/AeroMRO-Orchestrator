"""python -m app.cli init   -> create tables, seed data, train twin weights if missing (idempotent)."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .config import get_settings
from .db.seed import seed_app
from .db.session import init_db, make_engine
from .erp.seed import seed_erp
from .twin.ensemble import load_latest
from .twin.train import train_ensemble


def _ensure_dir(url: str) -> None:
    if url.startswith("sqlite:///"):
        Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)


def init() -> int:
    s = get_settings()
    _ensure_dir(s.database_url)
    _ensure_dir(s.erp_database_url)
    app_engine = make_engine(s.database_url)
    erp_engine = app_engine if s.erp_database_url == s.database_url else make_engine(s.erp_database_url)
    init_db(app_engine, erp_engine)
    print("database tables ready")
    print("seed (app):", seed_app(app_engine, s.sim_aircraft))
    print("seed (erp):", seed_erp(erp_engine))
    wd = Path(s.weights_dir)
    try:
        print("digital twin weights already present:", load_latest(wd).version, "(not retraining)")
    except FileNotFoundError:
        print("training the PINN ensemble (about 2 minutes on CPU) ...")
        t = time.time()
        m = train_ensemble(wd, progress=print)
        print(f"saved {m.version} in {time.time() - t:.0f}s")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    ap.add_argument("command", choices=["init"])
    ap.parse_args()
    return init()


if __name__ == "__main__":
    sys.exit(main())

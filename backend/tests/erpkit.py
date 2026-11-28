"""ERP test kit."""
from __future__ import annotations

from datetime import date

from app.db.session import init_db, make_engine
from app.erp.mock_erp import ErpBackend, MockErp
from app.erp.seed import seed_erp

TOKEN = "test-write-token"
T0 = 1_780_000_000.0  # fixed "now" (2026-05-28)


class Clock:
    def __init__(self, t: float = T0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


def make_erp(tmp_path, clock: Clock | None = None):
    clock = clock or Clock()
    eng = make_engine(f"sqlite:///{tmp_path / 'erp.db'}")
    init_db(eng)
    today = date.fromtimestamp(clock.t)
    seed_erp(eng, today=today, now=clock.t)
    backend = ErpBackend(eng, clock, write_token=TOKEN)
    return backend, MockErp(backend), clock

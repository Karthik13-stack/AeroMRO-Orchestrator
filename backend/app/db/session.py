"""Engine creation and idempotent schema initialisation."""
from __future__ import annotations

import threading

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from .models import Base, ErpBase


def make_engine(url: str) -> Engine:
    try:
        u = make_url(url)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            f"Invalid database URL {url!r}. Examples: sqlite:///data/aeromro.db or "
            "postgresql+psycopg://user:pass@host:5432/db"
        ) from exc
    kwargs: dict = {}
    if u.get_backend_name() == "sqlite":
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, **kwargs)
    if u.get_backend_name() == "sqlite":

        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _rec):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return eng


def init_db(app_engine: Engine, erp_engine: Engine | None = None) -> None:
    """Create all tables (idempotent)."""
    Base.metadata.create_all(app_engine)
    ErpBase.metadata.create_all(erp_engine or app_engine)


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


WRITE_LOCK = threading.RLock()

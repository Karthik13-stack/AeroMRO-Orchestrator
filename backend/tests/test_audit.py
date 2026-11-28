from sqlalchemy import text

from app.core.audit import AuditLog, GENESIS
from app.db.models import Base
from app.db.session import make_engine


def _log(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'a.db'}")
    Base.metadata.create_all(eng)
    return AuditLog(eng), eng


def _fill(log, n=5):
    for i in range(n):
        log.append("RUN-1", "agent", "step", {"i": i})


def test_chain_links_and_verifies(tmp_path):
    log, _ = _log(tmp_path)
    a = log.append("R", "x", "k", {"a": 1})
    b = log.append("R", "x", "k", {"a": 2})
    assert a["prev_hash"] == GENESIS and b["prev_hash"] == a["step_hash"]
    assert log.verify().ok and log.verify().checked == 2


def test_empty_chain_ok(tmp_path):
    log, _ = _log(tmp_path)
    assert log.verify().ok


def test_detects_modified_content(tmp_path):
    log, eng = _log(tmp_path)
    _fill(log)
    with eng.begin() as c:
        c.execute(text("UPDATE agent_steps SET data='{\"i\": 99}' WHERE seq=3"))
    r = log.verify()
    assert not r.ok and r.broken_at == 3


def test_detects_deleted_row(tmp_path):
    log, eng = _log(tmp_path)
    _fill(log)
    with eng.begin() as c:
        c.execute(text("DELETE FROM agent_steps WHERE seq=2"))
    r = log.verify()
    assert not r.ok and "gap" in r.reason


def test_detects_rewritten_hash(tmp_path):
    log, eng = _log(tmp_path)
    _fill(log)
    with eng.begin() as c:
        c.execute(text("UPDATE agent_steps SET step_hash=:h WHERE seq=4"), {"h": "f" * 64})
    assert not log.verify().ok


def test_detects_relinked_prev(tmp_path):
    log, eng = _log(tmp_path)
    _fill(log)
    with eng.begin() as c:
        c.execute(text("UPDATE agent_steps SET prev_hash=:h WHERE seq=3"), {"h": GENESIS})
    assert not log.verify().ok


def test_api_surface_is_append_and_verify_only():
    public = {n for n in dir(AuditLog) if not n.startswith("_")}
    assert not {n for n in public if n.startswith(("update", "delete", "remove", "edit", "rewrite", "set"))}

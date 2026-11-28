"""Explicit negative tests: no ticket without a valid signature; structural isolation of the ERP write path."""
import ast
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.core.audit import AuditLog
from app.core.errors import TicketRefusedError
from app.core.schemas import Engineer, SignedDecision
from app.core.signing import generate_keypair, sign_decision
from app.db.models import Base
from app.db.session import make_engine
from app.erp.errors import ErpPermissionError
from app.services.erp_write import ErpWriteCredential, InMemoryErpWriter
from app.services.ticket_service import TicketRefused, TicketService
from tests.factories import make_proposal

APP = Path(__file__).resolve().parents[1] / "app"


def make_service(tmp_path, engineers):
    eng = make_engine(f"sqlite:///{tmp_path / 'a.db'}")
    Base.metadata.create_all(eng)
    writer = InMemoryErpWriter("secret")
    svc = TicketService(writer, ErpWriteCredential("secret"), engineers.get, AuditLog(eng))
    return svc, writer


def eng(pub, **kw):
    base = dict(engineer_id="E1", name="n", role="CERTIFYING_ENGINEER", license_expires=date.today() + timedelta(days=30), public_key=pub)
    base.update(kw)
    return Engineer(**base)


def dec(priv, p, d="APPROVE", **kw):
    h = p.compute_hash()
    base = dict(proposal_id=p.proposal_id, engineer_id="E1", decision=d, payload_hash=h, signature=sign_decision(priv, d, h))
    base.update(kw)
    return SignedDecision(**base)


def test_agent_cannot_create_a_ticket_without_a_signature(tmp_path):
    svc, writer = make_service(tmp_path, {})
    p = make_proposal()
    with pytest.raises(TicketRefused) as ei:
        svc.create_ticket(p, None)
    assert ei.value.code == "NO_SIGNATURE" and writer.tickets == {}
    assert "required" in ei.value.detail  # the explicit missing-signature branch, not the malformed-payload one
    with pytest.raises(TicketRefused) as ei:
        svc.create_ticket(p, dec(generate_keypair()[0], p, signature=""))
    assert ei.value.code == "NO_SIGNATURE" and writer.tickets == {}


@pytest.mark.parametrize("case", ["tampered", "wrong_key", "expired", "reject_decision", "unknown"])
def test_invalid_signature_cases_create_nothing(tmp_path, case):
    priv, pub = generate_keypair()
    other, _ = generate_keypair()
    p = make_proposal()
    engs = {"E1": eng(pub, license_expires=date.today() - timedelta(days=1) if case == "expired" else date.today() + timedelta(days=9))}
    if case == "unknown":
        engs = {}
    svc, writer = make_service(tmp_path, engs)
    d = dec(other if case == "wrong_key" else priv, p, "REJECT" if case == "reject_decision" else "APPROVE")
    subject = p.model_copy(update={"rationale": "edited"}) if case == "tampered" else p
    with pytest.raises(TicketRefusedError):
        svc.create_ticket(subject, d)
    assert writer.tickets == {}


def test_valid_signature_creates_one_idempotent_ticket(tmp_path):
    priv, pub = generate_keypair()
    p = make_proposal()
    svc, writer = make_service(tmp_path, {"E1": eng(pub)})
    t1 = svc.create_ticket(p, dec(priv, p))
    t2 = svc.create_ticket(p, dec(priv, p))
    assert t1["ticket_id"] == t2["ticket_id"] and len(writer.tickets) == 1
    assert t1["payload_hash"] == p.compute_hash()


def test_writer_rejects_wrong_credential():
    w = InMemoryErpWriter("secret")
    with pytest.raises(ErpPermissionError):
        w.confirm_and_create_ticket(ErpWriteCredential("nope"), "P", "h", "E", "T", "now")


def test_credential_never_reveals_secret():
    c = ErpWriteCredential("hunter2")
    assert "hunter2" not in repr(c) and "hunter2" not in str(c)


def test_ticket_refused_is_core_error_subclass():
    assert issubclass(TicketRefused, TicketRefusedError)


# ---------------------------------------------------------------- structural
def _imports(path: Path) -> set[str]:
    out: set[str] = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            out.add(base)
            out |= {f"{base}.{a.name}".strip(".") for a in n.names}
    return out


def _rel(p: Path) -> str:
    return p.relative_to(APP).as_posix()


WRITE_ALLOWED = {"services/ticket_service.py", "services/erp_write.py", "services/system.py"}


def test_only_allowed_modules_import_the_ticket_or_erp_write_path():
    offenders = []
    for f in APP.rglob("*.py"):
        if _rel(f) in WRITE_ALLOWED:
            continue
        if any(m.endswith(("erp_write", "ticket_service")) or "erp_write" in m.split(".") or "ticket_service" in m.split(".")
               for m in _imports(f)):
            offenders.append(_rel(f))
    assert offenders == []


def test_confirm_path_mentioned_only_in_erp_backend_and_writer():
    allowed = {"erp/mock_erp.py", "services/erp_write.py"}
    offenders = [_rel(f) for f in APP.rglob("*.py") if "confirm_holds_and_create_ticket" in f.read_text(encoding="utf-8")
                 and _rel(f) not in allowed]
    assert offenders == []


def test_graph_package_never_imports_ticket_service_or_writer():
    for f in (APP / "graph").glob("*.py"):
        for m in _imports(f):
            assert "ticket_service" not in m and "erp_write" not in m and "mock_erp" not in m, (f.name, m)


def test_agents_do_not_import_the_erp_backend():
    for rel in ("erp/logistics_agent.py", "rag/agent.py"):
        for m in _imports(APP / rel):
            assert not m.endswith("mock_erp") and "ErpBackend" not in m, (rel, m)
    for f in list((APP / "twin").glob("*.py")) + list((APP / "rag").glob("*.py")):
        for m in _imports(f):
            assert "erp" not in m.split("."), (f.name, m)

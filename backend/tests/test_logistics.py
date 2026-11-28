import pytest

from app.core.errors import EscalationRequired
from app.core.llm import MockLLM
from app.core.schemas import RULEstimate
from app.erp.logistics_agent import LogisticsAgent
from tests.erpkit import make_erp
from tests.factories import make_proposal

H = 3600.0


def rul(p05=6000.0):
    return RULEstimate(component_id="C", p50_cycles=max(p05, 9000.0), p05_cycles=p05, damage_index=0.4,
                       model_version="t", ood_flag=False)


def agent(tmp_path, llm=None, ttl=4 * H):
    b, e, clk = make_erp(tmp_path)
    return b, e, clk, LogisticsAgent(e, llm or MockLLM(), clk, ttl_s=ttl)


def tasks():
    return make_proposal().tasks


def test_work_package_for_wing_spar(tmp_path):
    b, e, clk, ag = agent(tmp_path)
    r = ag.run("P1", tasks(), rul(), "SPAR-FIT-7001")
    assert r.slot and r.duration_h == 8
    from datetime import datetime
    assert datetime.fromisoformat(r.slot.start.replace("Z", "+00:00")).timestamp() >= clk.t + 24 * H
    assert [t.tech_id for t in r.technicians] == ["T-001"]
    assert {t.tool_id for t in r.tools} == {"EC-PROBE-57", "RS-57-04", "JACK-WING-SET"}
    assert {p.part_number for p in r.parts} == {"SEALANT-PR1422", "SPAR-FIT-7001"}
    assert next(p for p in r.parts if p.part_number == "SPAR-FIT-7001").contingent
    assert any("Lock-out" in s for s in r.safety)
    assert len(r.rationale) >= 20 and r.open_issues == []
    assert all(x.hold_id for x in r.parts + r.tools + r.technicians) and r.slot.hold_id


def test_scarce_spare_becomes_open_issue_for_second_proposal(tmp_path):
    b, e, clk, ag = agent(tmp_path)
    ag.run("P1", tasks(), rul(), "SPAR-FIT-7001")
    r2 = ag.run("P2", tasks(), rul(), "SPAR-FIT-7001")
    assert any("SPAR-FIT-7001" in i and "not available" in i for i in r2.open_issues)
    assert not any(p.part_number == "SPAR-FIT-7001" for p in r2.parts)  # no hold was placed for the missing spare


def test_late_slot_vs_conservative_deadline_is_flagged(tmp_path):
    b, e, clk, ag = agent(tmp_path)
    r = ag.run("P1", tasks(), rul(p05=1.0), "SPAR-FIT-7001")  # 1 cycle ~ 6 h of life
    assert any("deadline" in i for i in r.open_issues)


def test_redraft_does_not_double_hold(tmp_path):
    b, e, clk, ag = agent(tmp_path)
    ag.run("P1", tasks(), rul(), "SPAR-FIT-7001")
    r2 = ag.run("P1", tasks(), rul(), "SPAR-FIT-7001")
    assert r2.open_issues == []  # the single spare was released and re-held
    assert statuses_count(b, "P1", "parts", "HELD") == 2


def statuses_count(b, pid, kind, status):
    return sum(1 for r in b.holds_for(pid)[kind] if r["status"] == status)


def test_failure_releases_all_holds_and_reraises(tmp_path):
    b, e, clk, ag = agent(tmp_path, llm=MockLLM(flaky_failures=99))
    with pytest.raises(EscalationRequired):
        ag.run("P1", tasks(), rul(), "SPAR-FIT-7001")
    for kind in ("parts", "tools", "slots", "techs"):
        assert statuses_count(b, "P1", kind, "HELD") == 0
    assert b.stock("SPAR-FIT-7001") == 1


def test_unavailable_certification_is_reported_not_hidden(tmp_path):
    b, e, clk, ag = agent(tmp_path)
    from sqlalchemy import text  # all NDT-EC-L2 holders out
    with b.engine.begin() as c:
        c.execute(text("UPDATE erp_technicians SET cert_valid_until=0 WHERE tech_id IN ('T-001','T-005','T-006')"))
    r = ag.run("P1", tasks(), rul(), "SPAR-FIT-7001")
    assert any("NDT-EC-L2" in i for i in r.open_issues)

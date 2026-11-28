import threading

import pytest

from app.erp.errors import ErpPermissionError, HoldsLost
from app.erp.mock_erp import MockErp
from tests.erpkit import TOKEN, make_erp

H = 3600.0


def confirm(b, pid="P1"):
    return b.confirm_holds_and_create_ticket(TOKEN, pid, "a" * 64, "ENG-001", f"TK-{pid}", "2026-01-01T00:00:00Z")


def statuses(b, pid, kind):
    return sorted(r["status"] for r in b.holds_for(pid)[kind])


def test_stock_reserve_and_release(tmp_path):
    b, e, _ = make_erp(tmp_path)
    assert b.stock("SPAR-FIT-7001") == 1
    h = e.reserve_part("P1", "SPAR-FIT-7001", 1, 3600)
    assert h and b.stock("SPAR-FIT-7001") == 0
    assert e.reserve_part("P2", "SPAR-FIT-7001", 1, 3600) is None  # scarce spare, never oversold
    assert e.release_all("P1") == 1 and b.stock("SPAR-FIT-7001") == 1


def test_hold_ttl_expiry_frees_stock(tmp_path):
    b, e, clk = make_erp(tmp_path)
    e.reserve_part("P1", "SPAR-FIT-7001", 1, 3600)
    clk.advance(3599)
    assert b.stock("SPAR-FIT-7001") == 0
    clk.advance(2)
    assert b.stock("SPAR-FIT-7001") == 1
    assert statuses(b, "P1", "parts") == ["EXPIRED"]


def test_threaded_no_oversell(tmp_path):
    b, e, _ = make_erp(tmp_path)
    total = b.stock("HYD-FLT-210")
    assert total == 14
    got = []

    def worker(i):
        got.append(e.reserve_part(f"P{i}", "HYD-FLT-210", 1, 3600))

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(1 for g in got if g) == 14 and b.stock("HYD-FLT-210") == 0


def test_tooling_exclusive_over_overlap(tmp_path):
    b, e, clk = make_erp(tmp_path)
    t = clk.t + 100 * H
    assert e.reserve_tooling("P1", "EC-PROBE-57", t, t + 8 * H, 3600)
    assert e.reserve_tooling("P2", "EC-PROBE-57", t + 4 * H, t + 12 * H, 3600) is None
    assert e.reserve_tooling("P2", "EC-PROBE-57", t + 8 * H, t + 12 * H, 3600)  # touching, not overlapping
    assert e.reserve_tooling("P3", "NO-SUCH-TOOL", t, t + H, 3600) is None
    with pytest.raises(ValueError):
        e.reserve_tooling("P3", "EC-PROBE-57", t, t, 3600)


def test_slots_exclusive_and_filtered_by_duration(tmp_path):
    b, e, clk = make_erp(tmp_path)
    slots = e.check_hangar_slot(clk.t + 24 * H, 8)
    assert slots and all(s.start >= clk.t + 24 * H for s in slots)
    assert e.check_hangar_slot(clk.t + 24 * H, 20) == []  # slots are 16 h
    assert e.reserve_slot("P1", slots[0].slot_id, 3600)
    assert e.reserve_slot("P2", slots[0].slot_id, 3600) is None
    assert slots[0].slot_id not in {s.slot_id for s in e.check_hangar_slot(clk.t + 24 * H, 8)}


def test_roster_filters_certification_license_and_duty(tmp_path):
    b, e, clk = make_erp(tmp_path)
    s = e.check_hangar_slot(clk.t + 24 * H, 8)[0]
    ids = {t.tech_id for t in e.roster_technicians(["NDT-EC-L2"], s.start, s.start + 8 * H, 8)}
    assert "T-001" in ids and "T-006" in ids
    assert "T-004" not in ids  # certificate expired
    assert "T-005" not in ids  # 50 h this week
    ids_b = {t.tech_id for t in e.roster_technicians(["B1.1"], s.start, s.start + 8 * H, 8)}
    assert "T-003" not in ids_b  # 11 h already today + 8 > 12
    assert "T-002" in ids_b  # 4 + 8 = 12 is allowed
    assert not {t.tech_id for t in e.roster_technicians(["NOPE"], s.start, s.start + 8 * H, 8)}


def test_duty_limit_counts_active_holds_and_overlap(tmp_path):
    b, e, clk = make_erp(tmp_path)
    s = e.check_hangar_slot(clk.t + 24 * H, 8)[0]
    assert e.reserve_technician("P1", "T-001", s.start, s.start + 8 * H, 8, 3600)
    assert e.reserve_technician("P2", "T-001", s.start + 2 * H, s.start + 10 * H, 8, 3600) is None  # overlap
    assert e.reserve_technician("P2", "T-001", s.start + 8 * H, s.start + 13 * H, 5, 3600) is None  # 8 + 5 > 12 daily
    assert e.reserve_technician("P2", "T-001", s.start + 8 * H, s.start + 12 * H, 4, 3600)  # exactly 12


def test_release_all_retires_held_and_expired_never_confirmed(tmp_path):
    b, e, clk = make_erp(tmp_path)
    e.reserve_part("P1", "SEALANT-PR1422", 1, 100)
    e.reserve_part("P1", "FAST-KIT-57", 1, 100000)
    clk.advance(200)  # first expires
    e.reserve_part("P1", "CHIP-KIT-72", 1, 100000)
    confirm(b, "P1")  # confirms the two live holds, re-acquires the expired one
    assert statuses(b, "P1", "parts") == ["CONFIRMED"] * 3
    assert e.release_all("P1") == 0 and statuses(b, "P1", "parts") == ["CONFIRMED"] * 3


def test_release_all_clears_expired_so_redraft_then_confirm_works(tmp_path):
    b, e, clk = make_erp(tmp_path)
    e.reserve_part("P1", "SPAR-FIT-7001", 1, 100)
    clk.advance(200)
    assert statuses(b, "P1", "parts") == ["EXPIRED"]
    assert e.release_all("P1") == 1  # EXPIRED rows are retired too
    assert e.reserve_part("P1", "SPAR-FIT-7001", 1, 3600)
    t = confirm(b, "P1")
    assert t["ticket_id"] == "TK-P1"


def test_confirm_requires_credential(tmp_path):
    b, e, _ = make_erp(tmp_path)
    for bad in ("", "wrong"):
        with pytest.raises(ErpPermissionError):
            b.confirm_holds_and_create_ticket(bad, "P1", "a" * 64, "E", "T", "now")
    assert b.list_tickets() == []


def test_confirm_atomic_when_a_lapsed_hold_is_lost(tmp_path):
    b, e, clk = make_erp(tmp_path)
    s = e.check_hangar_slot(clk.t + 24 * H, 8)[0]
    e.reserve_part("P1", "FAST-KIT-57", 1, 10 ** 6)  # live
    e.reserve_part("P1", "SPAR-FIT-7001", 1, 60)  # will lapse
    e.reserve_slot("P1", s.slot_id, 10 ** 6)
    clk.advance(120)
    assert e.reserve_part("OTHER", "SPAR-FIT-7001", 1, 10 ** 6)  # someone else takes the last spare
    with pytest.raises(HoldsLost):
        confirm(b, "P1")
    assert b.list_tickets() == []
    assert "CONFIRMED" not in statuses(b, "P1", "parts") + statuses(b, "P1", "slots")  # nothing written


def test_confirm_reacquires_lapsed_hold_if_still_free(tmp_path):
    b, e, clk = make_erp(tmp_path)
    e.reserve_part("P1", "SPAR-FIT-7001", 1, 60)
    clk.advance(120)
    confirm(b, "P1")
    assert statuses(b, "P1", "parts") == ["CONFIRMED"] and b.stock("SPAR-FIT-7001") == 0


def test_confirm_is_idempotent_per_proposal(tmp_path):
    b, e, _ = make_erp(tmp_path)
    e.reserve_part("P1", "FAST-KIT-57", 1, 3600)
    a, c = confirm(b, "P1"), confirm(b, "P1")
    assert a["ticket_id"] == c["ticket_id"] and len(b.list_tickets()) == 1


def test_agent_facade_has_no_confirm_ticket_or_book_methods():
    names = [n for n in dir(MockErp) if not n.startswith("_")]
    assert names
    assert not [n for n in names if any(w in n.lower() for w in ("confirm", "ticket", "book"))]

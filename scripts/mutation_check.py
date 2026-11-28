"""Mutation checks: deliberately break each safety safeguard and confirm at least one test FAILS.

Usage:  python scripts/mutation_check.py [--only NAME ...]
Every mutated file is backed up first and restored in a finally block (and on the next start if a run was killed).
Exit code 0 only if every mutation was caught.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "app"
PY = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
BAK = ROOT / "data" / "mutation_backups"


@dataclass
class M:
    name: str
    file: str
    old: str
    new: str
    tests: list[str]
    ui: bool = False  # True: file is under frontend/src and tests are run with vitest


T = "backend/tests/"
MUTATIONS = [
    M("DRAFT-only literal", "core/schemas.py", 'status: Literal["DRAFT"] = "DRAFT"', 'status: str = "DRAFT"',
      [T + "test_core_validation.py::test_proposal_status_is_draft_only"]),
    M("signature hash comparison", "core/signing.py", "decision.payload_hash != recomputed", "False",
      [T + "test_signing_and_tickets.py::test_tampered_payload_fails_hash_mismatch"]),
    M("AST write-path isolation", "graph/orchestrator.py", "from .evidence import PANELS, build_panels, evidence_digest",
      "from .evidence import PANELS, build_panels, evidence_digest\nfrom ..services import ticket_service  # MUTATION",
      [T + "test_tickets.py::test_only_allowed_modules_import_the_ticket_or_erp_write_path",
       T + "test_tickets.py::test_graph_package_never_imports_ticket_service_or_writer"]),
    M("OOD stress check", "twin/ensemble.py", "if not (P.S_LO <= s_cur <= P.S_HI):", "if False:",
      [T + "test_twin.py::test_ood_inputs_flagged_and_conservative"]),
    M("p05 forced to p50", "twin/ensemble.py", "p05 = float(min(np.nanpercentile(pooled, 5), p50))", "p05 = p50",
      [T + "test_twin.py::test_p05_coverage_against_truth_from_the_prior"]),
    M("supersession following", "rag/agent.py", "head, path = corpus.head_of(key)", "head, path = doc, []",
      [T + "test_rag.py::test_superseded_documents_ignored_and_reported", T + "test_rag.py::test_ac002_expected_tasks"]),
    M("applicability gate", "rag/agent.py", "            if check.passed:\n                heads[head.key]", "            if True:\n                heads[head.key]",
      [T + "test_rag.py::test_msn_outside_effectivity_has_no_tasks", T + "test_rag.py::test_ac004_other_part_number"]),
    M("always-on coverage queries", "rag/agent.py", "queries = list(dict.fromkeys(plan.queries + coverage_queries(ctx.component_label)))",
      "queries = list(dict.fromkeys(plan.queries))", [T + "test_rag.py::test_useless_plan_still_finds_the_ad"]),
    M("hold expiry", "erp/mock_erp.py", "t.c.expires_at <= now).values(status=\"EXPIRED\")", "t.c.expires_at <= now - 1e12).values(status=\"EXPIRED\")",
      [T + "test_erp.py::test_hold_ttl_expiry_frees_stock"]),
    M("technician duty limits", "erp/mock_erp.py", "DAILY_LIMIT_H, WEEKLY_LIMIT_H = 12.0, 48.0", "DAILY_LIMIT_H, WEEKLY_LIMIT_H = 1e9, 1e9",
      [T + "test_erp.py::test_roster_filters_certification_license_and_duty"]),
    M("stock check", "erp/mock_erp.py", "if self._available(c, part_number, loc) >= qty:", "if True:",
      [T + "test_erp.py::test_stock_reserve_and_release", T + "test_erp.py::test_threaded_no_oversell"]),
    M("atomic confirmation", "erp/mock_erp.py",
      "        with self._lock, self.engine.begin() as c:\n            self._expire(c)\n            for r in c.execute(select(_PART).where(_PART.c.proposal_id == proposal_id, _PART.c.status.in_((\"HELD\", \"EXPIRED\")))).mappings().all():",
      "        with self._lock, self.engine.connect().execution_options(isolation_level=\"AUTOCOMMIT\") as c:\n            self._expire(c)\n            for r in c.execute(select(_PART).where(_PART.c.proposal_id == proposal_id, _PART.c.status.in_((\"HELD\", \"EXPIRED\")))).mappings().all():",
      [T + "test_erp.py::test_confirm_atomic_when_a_lapsed_hold_is_lost"]),
    M("release_all vs CONFIRMED", "erp/mock_erp.py", 'c.execute(update(t).where(t.c.proposal_id == proposal_id, t.c.status.in_(("HELD", "EXPIRED")))\n                               .values(status="RELEASED")).rowcount',
      'c.execute(update(t).where(t.c.proposal_id == proposal_id, t.c.status.in_(("HELD", "EXPIRED", "CONFIRMED")))\n                               .values(status="RELEASED")).rowcount',
      [T + "test_erp.py::test_release_all_retires_held_and_expired_never_confirmed"]),
    M("release_all vs EXPIRED", "erp/mock_erp.py", 'c.execute(update(t).where(t.c.proposal_id == proposal_id, t.c.status.in_(("HELD", "EXPIRED")))\n                               .values(status="RELEASED")).rowcount',
      'c.execute(update(t).where(t.c.proposal_id == proposal_id, t.c.status.in_(("HELD",)))\n                               .values(status="RELEASED")).rowcount',
      [T + "test_erp.py::test_release_all_clears_expired_so_redraft_then_confirm_works"]),
    M("evidence-viewed check", "graph/orchestrator.py", "            if missing:\n                return self._refuse(state, \"EVIDENCE_NOT_VIEWED\"",
      "            if False:\n                return self._refuse(state, \"EVIDENCE_NOT_VIEWED\"", [T + "test_graph.py::test_evidence_gate_requires_all_five_panels"]),
    M("gate-level signature check", "graph/orchestrator.py", "verify_signed_decision(self.d.stores.get_engineer(dec.engineer_id), dec, stored)",
      "None", [T + "test_graph.py::test_reject_and_changes_by_invalid_signer_are_refused"]),
    M("release on reject", "graph/orchestrator.py", "n = self.d.release_holds(pid)\n            self.d.stores.set_status(pid, \"REJECTED\")",
      "n = 0\n            self.d.stores.set_status(pid, \"REJECTED\")", [T + "test_graph.py::test_e2e_reject_releases_all_holds_and_stock"]),
    M("supersede/suppress policy", "graph/orchestrator.py", "if SEVERITY_RANK[ev.severity] <= SEVERITY_RANK[old[\"severity\"]]:", "if False:",
      [T + "test_graph.py::test_lower_or_equal_severity_is_suppressed"]),
    M("static traversal guard", "main.py", "and dist in target.parents", "and True", [T + "test_api.py::test_static_serving_and_path_traversal_guard"]),
    M("HTTP 422 mapping", "api/rest.py", 'return JSONResponse({"code": out["code"], "message": out["message"]}, status_code=422)',
      'return JSONResponse({"code": out["code"], "message": out["message"]}, status_code=200)', [T + "test_api.py::test_full_demo_flow_fault_to_ticket_and_kpis"]),
    M("ticket service requires signature", "services/ticket_service.py", 'if decision is None:\n            raise self._refuse(pid, "NO_SIGNATURE"',
      'if False:\n            raise self._refuse(pid, "NO_SIGNATURE"', [T + "test_tickets.py::test_agent_cannot_create_a_ticket_without_a_signature"]),
    M("audit chain linking", "core/audit.py", "if r.prev_hash != prev:", "if False:", [T + "test_audit.py::test_detects_relinked_prev"]),
    # ---- UI safeguards (vitest)
    M("UI stamp gate", "pages/review/SignOff.tsx", "  if (missing.length) needs.push(", "  if (false) needs.push(",
      ["src/__tests__/review.test.tsx"], ui=True),
    M("UI signed decision", "pages/review/SignOff.tsx", "const signature = await signDecision(key.stored.privateKey, decision, detail.payload_hash);",
      'const signature = "AAAA";', ["src/__tests__/review.test.tsx"], ui=True),
    M("UI dwell time", "pages/ReviewPage.tsx", "    }, dwellMs);", "    }, 0);", ["src/__tests__/review.test.tsx"], ui=True),
    M("UI evidence-digest check", "pages/ReviewPage.tsx", "ok: x === d.proposal.evidence_digest })).catch", "ok: true })).catch",
      ["src/__tests__/review.test.tsx"], ui=True),
]


def run(m: M) -> bool:
    path = (ROOT / "frontend" / "src" / m.file) if m.ui else (APP / m.file)
    text = path.read_text(encoding="utf-8")
    if text.count(m.old) != 1:
        print(f"  !! cannot apply mutation: pattern found {text.count(m.old)} times in {m.file}")
        return False
    BAK.mkdir(parents=True, exist_ok=True)
    backup = BAK / (("ui__" if m.ui else "") + m.file.replace("/", "__") + ".bak")
    shutil.copy2(path, backup)
    try:
        path.write_text(text.replace(m.old, m.new), encoding="utf-8", newline="")
        if m.ui:
            npx = "npx.cmd" if sys.platform == "win32" else "npx"
            r = subprocess.run([npx, "vitest", "run", *m.tests], cwd=ROOT / "frontend", capture_output=True, text=True, encoding="utf-8", errors="replace")
        else:
            r = subprocess.run([str(PY), "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *m.tests], cwd=ROOT,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        caught = r.returncode != 0
        print(f"  {'CAUGHT' if caught else 'SURVIVED  <-- test gap'}  ({'tests failed' if caught else 'all tests still pass'})")
        return caught
    finally:
        shutil.copy2(backup, path)
        backup.unlink()  # a backup only survives if this process is killed mid-run


def restore_leftovers() -> None:
    if BAK.exists():
        for b in BAK.glob("*.bak"):
            name = b.name[:-4]
            target = (ROOT / "frontend" / "src" / name[4:].replace("__", "/")) if name.startswith("ui__") else (APP / name.replace("__", "/"))
            shutil.copy2(b, target)
            print(f"restored leftover backup for {target.name}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    restore_leftovers()
    results = {}
    for m in MUTATIONS:
        if a.only and m.name not in a.only:
            continue
        print(f"[mutation] {m.name}")
        results[m.name] = run(m)
    bad = [k for k, v in results.items() if not v]
    print(f"\n{len(results) - len(bad)}/{len(results)} mutations caught" + (f"; NOT caught: {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

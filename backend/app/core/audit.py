"""Append-only, hash-chained audit log.

step_hash = SHA256(prev_hash_hex_ascii || canonical({run_id, ts, agent, kind, data})).
Genesis prev_hash is 64 zeros. The public surface is only ``append`` and ``verify``
(plus read helpers). verify() detects modified content, deleted rows (sequence
gap) and rewritten hashes. Honest limit: truncating the *tail* of the chain is not
detectable without external anchoring of the head hash (see PRODUCTION_HARDENING.md).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from ..db.models import AgentStep
from .canonical import canonical, sha256_hex

GENESIS = "0" * 64


@dataclass
class VerifyResult:
    ok: bool
    checked: int
    head_hash: str
    broken_at: Optional[int] = None
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "checked": self.checked, "head_hash": self.head_hash,
                "broken_at": self.broken_at, "reason": self.reason}


def compute_step_hash(prev_hash: str, run_id: str, ts: str, agent: str, kind: str, data: Any) -> str:
    body = canonical({"run_id": run_id, "ts": ts, "agent": agent, "kind": kind, "data": data})
    return sha256_hex(prev_hash.encode("ascii") + body.encode("utf-8"))


class AuditLog:
    def __init__(self, engine: Engine):
        self._engine = engine
        self._lock = threading.Lock()

    def append(self, run_id: str, agent: str, kind: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with self._lock, Session(self._engine) as s, s.begin():
            last = s.execute(select(AgentStep).order_by(AgentStep.seq.desc()).limit(1)).scalar_one_or_none()
            seq = (last.seq + 1) if last else 1
            prev = last.step_hash if last else GENESIS
            h = compute_step_hash(prev, run_id, ts, agent, kind, data)
            s.add(AgentStep(seq=seq, run_id=run_id, ts=ts, agent=agent, kind=kind, data=data,
                            prev_hash=prev, step_hash=h))
        return {"seq": seq, "run_id": run_id, "ts": ts, "agent": agent, "kind": kind, "data": data,
                "prev_hash": prev, "step_hash": h}

    def verify(self) -> VerifyResult:
        with Session(self._engine) as s:
            rows = s.execute(select(AgentStep).order_by(AgentStep.seq)).scalars().all()
        prev, expected_seq = GENESIS, 1
        for r in rows:
            if r.seq != expected_seq:
                return VerifyResult(False, expected_seq - 1, prev, r.seq, f"sequence gap before step {r.seq} (row deleted?)")
            if r.prev_hash != prev:
                return VerifyResult(False, expected_seq - 1, prev, r.seq, "prev_hash does not link to the previous step")
            h = compute_step_hash(prev, r.run_id, r.ts, r.agent, r.kind, r.data)
            if h != r.step_hash:
                return VerifyResult(False, expected_seq - 1, prev, r.seq, "step content or hash was modified")
            prev, expected_seq = r.step_hash, expected_seq + 1
        return VerifyResult(True, len(rows), prev)

    # ---- read helpers
    def steps(self, run_prefix: str | None = None, limit: int | None = None, offset: int = 0,
              newest_first: bool = False, run_id: str | None = None) -> list[dict[str, Any]]:
        q = select(AgentStep)
        if run_id:
            q = q.where(AgentStep.run_id == run_id)
        elif run_prefix:
            q = q.where(AgentStep.run_id.like(run_prefix + "%"))
        q = q.order_by(AgentStep.seq.desc() if newest_first else AgentStep.seq).offset(offset)
        if limit:
            q = q.limit(limit)
        with Session(self._engine) as s:
            return [_row(r) for r in s.execute(q).scalars()]

    def count(self) -> int:
        with Session(self._engine) as s:
            return s.execute(select(func.count()).select_from(AgentStep)).scalar_one()

    def head_hash(self) -> str:
        with Session(self._engine) as s:
            last = s.execute(select(AgentStep).order_by(AgentStep.seq.desc()).limit(1)).scalar_one_or_none()
        return last.step_hash if last else GENESIS


def _row(r: AgentStep) -> dict[str, Any]:
    return {"seq": r.seq, "run_id": r.run_id, "ts": r.ts, "agent": r.agent, "kind": r.kind,
            "data": r.data, "prev_hash": r.prev_hash, "step_hash": r.step_hash}

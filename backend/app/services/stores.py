"""Persistence helpers (SQLAlchemy sessions) used by the orchestrator and the API."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from ..core.schemas import Engineer, WorkPackageProposal
from ..db.models import (AgentRun, AnomalyEventRow, EngineerRow, EvidenceView, FleetCostParam, HitlReview,
                         MandatoryTaskRow, SignatureRow, TaskCitationRow, TwinRun, WorkProposalRow)

PANELS = ("anomaly", "twin", "citations", "logistics", "reasoning")
OPEN_STATUS = "PENDING_REVIEW"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Stores:
    def __init__(self, engine: Engine):
        self.engine = engine

    # ------------------------------------------------------------ engineers
    @staticmethod
    def _eng(r: EngineerRow) -> Engineer:
        return Engineer(engineer_id=r.engineer_id, name=r.name, role=r.role,  # type: ignore[arg-type]
                        license_expires=date.fromisoformat(r.license_expires), public_key=r.public_key or "",
                        key_expires=date.fromisoformat(r.key_expires) if r.key_expires else None, key_revoked=r.key_revoked)

    def get_engineer(self, engineer_id: str) -> Optional[Engineer]:
        with Session(self.engine) as s:
            r = s.get(EngineerRow, engineer_id)
            return self._eng(r) if r else None

    def list_engineers(self) -> list[Engineer]:
        with Session(self.engine) as s:
            return [self._eng(r) for r in s.execute(select(EngineerRow).order_by(EngineerRow.engineer_id)).scalars()]

    def set_engineer_key(self, engineer_id: str, public_key: str) -> None:
        with Session(self.engine) as s, s.begin():
            s.execute(update(EngineerRow).where(EngineerRow.engineer_id == engineer_id).values(public_key=public_key, key_revoked=False))

    # ------------------------------------------------------------ proposals
    def get_proposal_row(self, proposal_id: str) -> Optional[dict[str, Any]]:
        with Session(self.engine) as s:
            r = s.get(WorkProposalRow, proposal_id)
            return self._prow(r) if r else None

    @staticmethod
    def _prow(r: WorkProposalRow) -> dict[str, Any]:
        return {"proposal_id": r.proposal_id, "window_key": r.window_key, "component_id": r.component_id,
                "aircraft_id": r.aircraft_id, "severity": r.severity, "status": r.status, "revision": r.revision,
                "payload": r.payload, "payload_hash": r.payload_hash, "evidence": r.evidence,
                "created_at": r.created_at, "updated_at": r.updated_at}

    def get_proposal(self, proposal_id: str) -> Optional[WorkPackageProposal]:
        row = self.get_proposal_row(proposal_id)
        return WorkPackageProposal.model_validate(row["payload"]) if row else None

    def list_proposals(self, status: Optional[str] = None) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            q = select(WorkProposalRow).order_by(WorkProposalRow.created_at.desc(), WorkProposalRow.proposal_id)
            if status:
                q = q.where(WorkProposalRow.status == status)
            return [self._prow(r) for r in s.execute(q).scalars()]

    def open_for_component(self, component_id: str) -> Optional[dict[str, Any]]:
        with Session(self.engine) as s:
            r = s.execute(select(WorkProposalRow).where(WorkProposalRow.component_id == component_id,
                                                        WorkProposalRow.status == OPEN_STATUS)).scalars().first()
            return self._prow(r) if r else None

    def save_proposal(self, p: WorkPackageProposal, evidence: dict[str, Any], status: str = OPEN_STATUS) -> str:
        h = p.compute_hash()
        payload = p.model_dump(mode="json")
        with Session(self.engine) as s, s.begin():
            row = s.get(WorkProposalRow, p.proposal_id)
            if row is None:
                s.add(WorkProposalRow(proposal_id=p.proposal_id, window_key=p.window_key, component_id=p.component_id,
                                      aircraft_id=p.aircraft_id, severity=p.severity, status=status, revision=p.revision,
                                      payload=payload, payload_hash=h, evidence=evidence, created_at=now_iso(), updated_at=now_iso()))
            else:
                row.payload, row.payload_hash, row.evidence = payload, h, evidence
                row.revision, row.status, row.updated_at = p.revision, status, now_iso()
            # normalised copy of tasks + citations
            ids = s.execute(select(MandatoryTaskRow.id).where(MandatoryTaskRow.proposal_id == p.proposal_id)).scalars().all()
            if ids:
                s.execute(delete(TaskCitationRow).where(TaskCitationRow.mandatory_task_id.in_(ids)))
                s.execute(delete(MandatoryTaskRow).where(MandatoryTaskRow.proposal_id == p.proposal_id))
            for t in p.tasks:
                mt = MandatoryTaskRow(proposal_id=p.proposal_id, task_id=t.task_id, doc_id=t.doc_id, title=t.title,
                                      payload=t.model_dump(mode="json"))
                s.add(mt)
                s.flush()
                for c in t.citations:
                    s.add(TaskCitationRow(mandatory_task_id=mt.id, chunk_id=c.chunk_id, doc_id=c.doc_id, revision=c.revision))
        return h

    def set_status(self, proposal_id: str, status: str) -> None:
        with Session(self.engine) as s, s.begin():
            s.execute(update(WorkProposalRow).where(WorkProposalRow.proposal_id == proposal_id)
                      .values(status=status, updated_at=now_iso()))

    def window_seen(self, window_key: str) -> bool:
        with Session(self.engine) as s:
            return s.execute(select(func.count()).select_from(WorkProposalRow).where(WorkProposalRow.window_key == window_key)).scalar_one() > 0

    # ----------------------------------------------------------- twin / runs
    def save_twin_run(self, proposal_id: str, component_id: str, rul: dict, curve: Optional[dict]) -> None:
        with Session(self.engine) as s, s.begin():
            s.add(TwinRun(proposal_id=proposal_id, component_id=component_id, model_version=rul["model_version"],
                          rul=rul, curve=curve, created_at=now_iso()))

    def start_run(self, run_id: str, proposal_id: str) -> bool:
        """Returns False if this run id already exists (duplicate event)."""
        with Session(self.engine) as s, s.begin():
            if s.get(AgentRun, run_id) is not None:
                return False
            s.add(AgentRun(run_id=run_id, proposal_id=proposal_id, status="RUNNING", started_at=now_iso()))
            return True

    def finish_run(self, run_id: str, status: str) -> None:
        with Session(self.engine) as s, s.begin():
            s.execute(update(AgentRun).where(AgentRun.run_id == run_id).values(status=status, finished_at=now_iso()))

    def list_runs(self) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            return [{"run_id": r.run_id, "proposal_id": r.proposal_id, "status": r.status, "started_at": r.started_at,
                     "finished_at": r.finished_at} for r in s.execute(select(AgentRun).order_by(AgentRun.started_at.desc())).scalars()]

    # -------------------------------------------------------------- anomalies
    def save_event(self, ev: Any) -> None:
        with Session(self.engine) as s, s.begin():
            if s.get(AnomalyEventRow, ev.event_id) is None:
                s.add(AnomalyEventRow(event_id=ev.event_id, aircraft_id=ev.aircraft_id, component_id=ev.component_id,
                                      window_key=ev.window_key, severity=ev.severity, payload=ev.model_dump(mode="json"),
                                      detected_at=ev.detected_at))

    def list_events(self, limit: int = 200, aircraft_id: Optional[str] = None) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            q = select(AnomalyEventRow).order_by(AnomalyEventRow.detected_at.desc(), AnomalyEventRow.event_id.desc()).limit(limit)
            if aircraft_id:
                q = q.where(AnomalyEventRow.aircraft_id == aircraft_id)
            return [r.payload for r in s.execute(q).scalars()]

    # --------------------------------------------------------- evidence views
    def record_view(self, proposal_id: str, engineer_id: str, panel: str, payload_hash: str) -> None:
        with Session(self.engine) as s, s.begin():
            exists = s.execute(select(func.count()).select_from(EvidenceView).where(
                EvidenceView.proposal_id == proposal_id, EvidenceView.engineer_id == engineer_id,
                EvidenceView.panel == panel, EvidenceView.payload_hash == payload_hash)).scalar_one()
            if not exists:
                s.add(EvidenceView(proposal_id=proposal_id, engineer_id=engineer_id, panel=panel,
                                   payload_hash=payload_hash, viewed_at=now_iso()))

    def viewed_panels(self, proposal_id: str, engineer_id: str, payload_hash: str) -> set[str]:
        with Session(self.engine) as s:
            return set(s.execute(select(EvidenceView.panel).where(
                EvidenceView.proposal_id == proposal_id, EvidenceView.engineer_id == engineer_id,
                EvidenceView.payload_hash == payload_hash)).scalars())

    # ------------------------------------------------------ reviews/signatures
    def record_review(self, proposal_id: str, engineer_id: str, decision: str, payload_hash: str, notes: str,
                      signature: str) -> None:
        with Session(self.engine) as s, s.begin():
            s.add(HitlReview(proposal_id=proposal_id, engineer_id=engineer_id, decision=decision, payload_hash=payload_hash,
                             notes=notes, created_at=now_iso()))
            s.add(SignatureRow(proposal_id=proposal_id, engineer_id=engineer_id, decision=decision,
                               payload_hash=payload_hash, signature=signature, created_at=now_iso()))

    def list_reviews(self, proposal_id: str) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            return [{"engineer_id": r.engineer_id, "decision": r.decision, "payload_hash": r.payload_hash, "notes": r.notes,
                     "created_at": r.created_at} for r in s.execute(select(HitlReview).where(HitlReview.proposal_id == proposal_id).order_by(HitlReview.id)).scalars()]

    # -------------------------------------------------------------- cost params
    def get_params(self) -> dict[str, float]:
        with Session(self.engine) as s:
            return {r.name: r.value for r in s.execute(select(FleetCostParam)).scalars()}

    def set_param(self, name: str, value: float) -> None:
        with Session(self.engine) as s, s.begin():
            r = s.get(FleetCostParam, name)
            if r is None:
                raise KeyError(name)
            r.value = value

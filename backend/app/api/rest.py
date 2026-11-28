"""REST API (all routes under /api). NOTE: the demo API has NO authentication - see ARCHITECTURE.md threat model."""
from __future__ import annotations

import asyncio
import math
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from ..core.signing import key_fingerprint, signing_message, verify_signature
from ..graph.evidence import PANELS
from ..hotpath.models import CHANNELS
from ..services import fleet
from ..services.kpi import DEFAULT_PARAMS, compute_kpis, validate_param
from ..services.runtime import Runtime
from .deps import get_rt

router = APIRouter(prefix="/api")
VERSION = "1.0.0"
DISCLAIMER = "Synthetic data. Decision-support only. Not flight-certified software."


class FaultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    aircraft_id: str
    kind: str
    rate: Optional[float] = None


class ViewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engineer_id: str
    panel: str


class KeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    public_key: str


def _summary(row: dict[str, Any]) -> dict[str, Any]:
    p = row["payload"]
    info = fleet.component_info(row["component_id"])
    return {"proposal_id": row["proposal_id"], "component_id": row["component_id"], "component_label": fleet.DISPLAY[info.component_type],
            "aircraft_id": row["aircraft_id"], "severity": row["severity"], "status": row["status"], "revision": row["revision"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], "p05_cycles": p["rul"]["p05_cycles"],
            "p50_cycles": p["rul"]["p50_cycles"], "ood_flag": p["rul"]["ood_flag"], "payload_hash": row["payload_hash"],
            "open_issues": len(p["open_issues"])}


# -------------------------------------------------------------------- health
@router.get("/health")
def health(rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    v = rt.system.audit.verify()
    return {"status": "ok" if v.ok else "degraded", "version": VERSION, "audit": v.as_dict(), "sim": rt.status(),
            "llm": rt.system.llm.name, "twin_model": rt.system.twin.version, "embedder": rt.system.retriever.embedder_name,
            "stream": "kafka" if rt.settings.kafka_bootstrap else "in-process", "disclaimer": DISCLAIMER}


# ------------------------------------------------------------------- aircraft
@router.get("/aircraft")
def aircraft(rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    open_rows = rt.system.stores.list_proposals("PENDING_REVIEW")
    out = []
    for ac in rt.sim.aircraft:
        info = fleet.aircraft_info(ac)
        mine = [r for r in open_rows if r["aircraft_id"] == ac]
        out.append({**info, "components": [{"component_id": c.component_id, "type": c.component_type,
                                            "label": fleet.DISPLAY[c.component_type], "part_number": c.part_number}
                                           for c in fleet.all_components(rt.settings.sim_aircraft) if c.aircraft_id == ac],
                    "open_proposals": len(mine),
                    "worst_severity": max((r["severity"] for r in mine), key=lambda s: ["ADVISORY", "CAUTION", "WARNING"].index(s), default=None),
                    "faults": [f for f in rt.faults if f["aircraft_id"] == ac]})
    return out


@router.get("/aircraft/{aircraft_id}/telemetry")
def telemetry(aircraft_id: str, rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    if aircraft_id not in rt.sim.aircraft:
        raise HTTPException(404, f"unknown aircraft {aircraft_id}")
    series = {ch.channel: {"own": list(rt.series.get(f"{aircraft_id}|{ch.channel}", [])),
                           "others": {a: list(rt.series.get(f"{a}|{ch.channel}", [])) for a in rt.sim.aircraft if a != aircraft_id},
                           "unit": ch.unit, "component_id": f"{aircraft_id}-{ch.suffix}"} for ch in CHANNELS}
    return {"aircraft_id": aircraft_id, "series": series, "flight": rt.sim.flight}


@router.get("/anomalies")
def anomalies(limit: int = Query(200, ge=1, le=1000), aircraft_id: Optional[str] = None, rt: Runtime = Depends(get_rt)):
    return rt.system.stores.list_events(limit, aircraft_id)


# ------------------------------------------------------------------ proposals
@router.get("/proposals")
def proposals(status: Optional[str] = None, rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    return [_summary(r) for r in rt.system.stores.list_proposals(status)]


def _must(rt: Runtime, pid: str) -> dict[str, Any]:
    row = rt.system.stores.get_proposal_row(pid)
    if row is None:
        raise HTTPException(404, f"unknown proposal {pid}")
    return row


@router.get("/proposals/{pid}")
def proposal_detail(pid: str, engineer_id: Optional[str] = None, rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    row = _must(rt, pid)
    st = rt.system.stores
    viewed = sorted(st.viewed_panels(pid, engineer_id, row["payload_hash"])) if engineer_id else []
    ticket = rt.system.erp_backend.get_ticket(pid)
    h = row["payload_hash"]
    return {"proposal_id": pid, "status": row["status"], "revision": row["revision"], "proposal": row["payload"], "payload_hash": h,
            "evidence": row["evidence"], "viewed_panels": viewed, "evidence_ok": set(viewed) >= set(PANELS),
            "panels": list(PANELS), "reviews": st.list_reviews(pid), "ticket": ticket,
            "signing_messages": {d: signing_message(d, h).decode() for d in ("APPROVE", "REJECT", "REQUEST_CHANGES")},
            "component_label": fleet.DISPLAY[fleet.component_info(row["component_id"]).component_type]}


@router.post("/proposals/{pid}/evidence-views")
def evidence_view(pid: str, body: ViewIn, rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    row = _must(rt, pid)
    if rt.system.stores.get_engineer(body.engineer_id) is None:
        raise HTTPException(404, f"unknown engineer {body.engineer_id}")
    if row["status"] != "PENDING_REVIEW":
        raise HTTPException(409, f"proposal is {row['status']}; evidence can no longer be recorded")
    if body.panel not in PANELS:
        raise HTTPException(422, f"panel must be one of {', '.join(PANELS)}")
    rt.system.stores.record_view(pid, body.engineer_id, body.panel, row["payload_hash"])
    viewed = sorted(rt.system.stores.viewed_panels(pid, body.engineer_id, row["payload_hash"]))
    return {"viewed_panels": viewed, "evidence_ok": set(viewed) >= set(PANELS)}


@router.post("/proposals/{pid}/review")
async def review(pid: str, body: dict[str, Any], rt: Runtime = Depends(get_rt)):
    row = _must(rt, pid)
    if row["status"] != "PENDING_REVIEW":
        raise HTTPException(409, f"proposal is already {row['status']}")
    out = await asyncio.to_thread(rt.system.orchestrator.resume, pid, body)
    if out["refusal"]:
        return JSONResponse({"code": out["code"], "message": out["message"]}, status_code=422)
    return {"status": out["status"], "ticket": out["ticket"], "proposal_id": pid}


@router.get("/tickets")
def tickets(rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    return rt.system.erp_backend.list_tickets()


# ------------------------------------------------------------------ engineers
@router.get("/engineers")
def engineers(rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    return [{"engineer_id": e.engineer_id, "name": e.name, "role": e.role, "license_expires": e.license_expires.isoformat(),
             "has_key": bool(e.public_key), "key_fingerprint": key_fingerprint(e.public_key), "public_key": e.public_key,
             "key_revoked": e.key_revoked} for e in rt.system.stores.list_engineers()]


@router.put("/engineers/{eid}/key")
def enroll_key(eid: str, body: KeyIn, rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    if not rt.settings.demo_key_enrollment:
        raise HTTPException(403, "demo key enrollment is disabled (DEMO_KEY_ENROLLMENT=false)")
    if rt.system.stores.get_engineer(eid) is None:
        raise HTTPException(404, f"unknown engineer {eid}")
    try:  # must parse as an ECDSA P-256 SPKI key
        verify_signature(body.public_key, "APPROVE", "0" * 64, "AAAA")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    rt.system.stores.set_engineer_key(eid, body.public_key)
    rt.system.audit.append("operator", "operator", "key_enrolled", {"engineer_id": eid, "fingerprint": key_fingerprint(body.public_key)})
    return {"engineer_id": eid, "key_fingerprint": key_fingerprint(body.public_key)}


# ---------------------------------------------------------------------- audit
@router.get("/audit")
def audit(limit: int = Query(40, ge=1, le=500), offset: int = Query(0, ge=0), newest_first: bool = True,
          rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    return {"steps": rt.system.audit.steps(limit=limit, offset=offset, newest_first=newest_first),
            "total": rt.system.audit.count(), "head_hash": rt.system.audit.head_hash()}


@router.get("/audit/verify")
def audit_verify(rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    return rt.system.audit.verify().as_dict()


# ------------------------------------------------------------------------ KPIs
def _params(rt: Runtime) -> dict[str, float]:
    p = {k: v[0] for k, v in DEFAULT_PARAMS.items()}
    p.update(rt.system.stores.get_params())
    return p


@router.get("/kpis")
def kpis(rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    ticketed = [r["payload"] for r in rt.system.stores.list_proposals("TICKETED")]
    return compute_kpis(ticketed, _params(rt))


@router.get("/cost-params")
def cost_params(rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    cur = _params(rt)
    return [{"name": k, "value": cur[k], "unit": u, "description": d, "default": v} for k, (v, u, d) in DEFAULT_PARAMS.items()]


@router.put("/cost-params")
def put_cost_params(body: dict[str, Any], rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    try:
        clean = {k: validate_param(k, v) for k, v in body.items()}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    for k, v in clean.items():
        rt.system.stores.set_param(k, v)
    if clean:
        rt.system.audit.append("operator", "operator", "cost_params_changed", clean)
    return cost_params(rt)


# --------------------------------------------------------------- faults / sim
@router.post("/faults")
def post_fault(body: FaultIn, rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    try:
        return rt.inject_fault(body.aircraft_id, body.kind, body.rate)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/faults")
def get_faults(rt: Runtime = Depends(get_rt)) -> list[dict[str, Any]]:
    return rt.faults


@router.get("/sim")
def sim_status(rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    return rt.status()


@router.post("/sim/step")
async def sim_step(n: int = Query(1, ge=1, le=500), wait: bool = False, rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    await rt.step(n, wait)
    return rt.status()


@router.post("/sim/pause")
def sim_pause(rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    rt.pause()
    return rt.status()


@router.post("/sim/resume")
def sim_resume(rt: Runtime = Depends(get_rt)) -> dict[str, Any]:
    rt.resume()
    return rt.status()


# ------------------------------------------------- story-page simulation (isolated: never writes operational data)
@router.post("/sim/inject-fault")
async def sim_inject_fault(request: Request) -> dict[str, Any]:
    return {"run_id": request.app.state.sim_service.start(), "simulation": True}


@router.get("/sim/{run_id}")
def sim_run(run_id: str, request: Request):
    run = request.app.state.sim_service.get(run_id)
    if run is None:
        return JSONResponse({"detail": f"unknown simulation run {run_id}", "simulation": True}, status_code=404)
    return run

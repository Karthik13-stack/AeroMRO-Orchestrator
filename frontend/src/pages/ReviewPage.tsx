import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { evidenceDigest } from "../lib/canonical";
import { groupHash } from "../lib/format";
import { PANELS } from "../lib/panels";
import type { PanelId } from "../lib/types";
import { useAsync } from "../hooks/useAsync";
import { useEngineerId } from "../hooks/engineer";
import { Callout, ErrorNote, Loading, SeverityBadge } from "../components/marks";
import SignOff from "./review/SignOff";
import { AnomalyTab, CitationsTab, LogisticsTab, ReasoningTab, TwinTab } from "./review/tabs";

export default function ReviewPage({ dwellMs = 900, proposalTick = 0 }: { dwellMs?: number; proposalTick?: number }) {
  const { id = "" } = useParams();
  const [engineerId, setEngineerId] = useEngineerId();
  const engineers = useAsync(api.engineers, []);
  const detail = useAsync(() => api.proposal(id, engineerId), [id, engineerId, proposalTick]);
  const [tab, setTab] = useState<PanelId>("anomaly");
  const [digestRes, setDigestRes] = useState<{ key: string; ok: boolean } | null>(null);
  const [stamped, setStamped] = useState<Set<PanelId>>(new Set());
  const posting = useRef<Set<string>>(new Set());

  const d = detail.data;
  const hash = d?.payload_hash ?? "";
  const viewed = new Set<PanelId>([...(d?.viewed_panels ?? []), ...stamped]);

  // the evidence on screen must match the digest bound into the signed hash. The result is keyed by hash + digest + evidence size, so it stays
  // stable across harmless refreshes but is pending (null, signing disabled) as soon as anything about the proposal or its evidence changes.
  const digestKey = d ? `${d.payload_hash}|${d.proposal.evidence_digest}|${JSON.stringify(d.evidence).length}` : "";
  useEffect(() => {
    if (!d) return;
    let alive = true;
    const key = digestKey;
    evidenceDigest(d.evidence).then((x) => alive && setDigestRes({ key, ok: x === d.proposal.evidence_digest })).catch(() => alive && setDigestRes({ key, ok: false }));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d]);
  const digestOk: boolean | null = digestRes && digestRes.key === digestKey ? digestRes.ok : null;

  // a new revision/hash resets local stamps (views are bound to the payload hash server-side)
  useEffect(() => { setStamped(new Set()); posting.current = new Set(); }, [hash, engineerId]);

  // inspection stamp: the tab must stay open for dwellMs before the server records the view
  useEffect(() => {
    if (!d || d.status !== "PENDING_REVIEW" || viewed.has(tab)) return;
    const key = `${hash}|${engineerId}|${tab}`;
    const t = setTimeout(() => {
      if (posting.current.has(key)) return;
      posting.current.add(key);
      api.recordView(id, engineerId, tab)
        .then((r) => setStamped((s) => new Set([...s, ...r.viewed_panels])))
        .catch(() => posting.current.delete(key));
    }, dwellMs);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, d, engineerId, dwellMs]);

  if (detail.loading && !d) return <div className="page"><Loading what="proposal" /></div>;
  if (detail.error || !d) return <div className="page"><p><Link to="/proposals">← Proposals</Link></p><ErrorNote error={detail.error ?? "not found"} /></div>;
  const p = d.proposal;
  const ev = d.evidence;

  return (
    <div className="page">
      <p><Link to="/proposals">← Proposals</Link></p>
      <div className="row spread">
        <div><h1 style={{ marginBottom: 4 }}>{d.component_label} <span className="muted">· {p.aircraft_id}</span></h1><span className="muted mono">{d.proposal_id} · revision {d.revision}</span></div>
        <div className="row"><SeverityBadge severity={p.severity} /><span className="chip">{d.status.replace("_", " ")}</span></div>
      </div>

      <section className="hud hud-pad" style={{ margin: "16px 0" }} aria-label="Proposal hash">
        <span className="eyebrow">Proposal hash (SHA-256 of the canonical JSON of this exact proposal)</span>
        <div className="hash" aria-label={`Proposal hash ${hash}`}>{groupHash(hash).map((g, i) => <span key={i}>{g}</span>)}</div>
        <p className="muted" style={{ margin: "8px 0 0", fontSize: 14 }}>Your signature covers this hash. Any edit to the proposal or its evidence changes it and requires a new signature.</p>
      </section>

      {p.open_issues.length > 0 && <Callout kind="bad" title={`${p.open_issues.length} open issue(s): `}>The issues must be resolved before this proposal can be signed off.</Callout>}
      {digestOk === false && <Callout kind="bad" title="Evidence integrity warning. ">The evidence shown here does not match the digest inside the signed proposal. Signing is disabled.</Callout>}
      {d.ticket && <Callout kind="ok" title="Work ticket issued: ">{d.ticket.ticket_id} (by {d.ticket.engineer_id}).</Callout>}

      <div className="tabs" role="tablist" aria-label="Evidence">
        {PANELS.map((pn) => (
          <button key={pn.id} role="tab" id={`tab-${pn.id}`} aria-selected={tab === pn.id} aria-controls={`panel-${pn.id}`} className="tab" onClick={() => setTab(pn.id)}>
            <span className={`stamp ${viewed.has(pn.id) ? "done" : ""}`} role="img" aria-label={viewed.has(pn.id) ? "inspected" : "not yet inspected"}>{viewed.has(pn.id) ? "✓" : ""}</span>
            {pn.label}
          </button>
        ))}
        <a className="tab" href="#sign-off" style={{ textDecoration: "none", marginLeft: "auto" }}>Go to sign-off ↓</a>
      </div>
      <section className="hud hud-pad" role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} style={{ marginBottom: 16 }}>
        {tab === "anomaly" && <AnomalyTab ev={ev.anomaly} />}
        {tab === "twin" && <TwinTab twin={ev.twin} />}
        {tab === "citations" && <CitationsTab cit={ev.citations} />}
        {tab === "logistics" && <LogisticsTab lg={ev.logistics} />}
        {tab === "reasoning" && <ReasoningTab r={ev.reasoning} />}
      </section>

      {engineers.data && (
        <SignOff detail={d} engineers={engineers.data} engineerId={engineerId} onEngineer={setEngineerId}
          viewed={[...viewed]} digestOk={digestOk} onChanged={() => { detail.reload(); engineers.reload(); }} />
      )}
      {d.reviews.length > 0 && (
        <section className="hud hud-pad" style={{ marginTop: 16 }}><h2>Decisions recorded</h2>
          <ul>{d.reviews.map((r, i) => <li key={i}><span className="mono">{r.engineer_id}</span> {r.decision}{r.notes ? `: ${r.notes}` : ""}</li>)}</ul></section>
      )}
    </div>
  );
}
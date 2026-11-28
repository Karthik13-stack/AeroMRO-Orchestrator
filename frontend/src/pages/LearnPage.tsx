import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useEngineerId } from "../hooks/engineer";
import { useAsync } from "../hooks/useAsync";
import type { LiveState } from "../hooks/useLive";
import { api } from "../lib/api";
import DetectorLab from "./learn/DetectorLab";
import { HashLab, ValueLab } from "./learn/Labs";
import PipelineSim from "./learn/PipelineSim";

const SECTIONS = [
  ["what", "What it is"], ["pipeline", "Watch the pipeline"], ["practice", "Use it, step by step"], ["detector", "Try the detector"],
  ["signing", "Why signing matters"], ["value", "Business value"], ["reference", "Roles, terms, limits"],
] as const;

/** Live checklist: every tick comes from the server, so it follows what you actually do. */
function Walkthrough({ live }: { live: LiveState }) {
  const [engineerId] = useEngineerId();
  const state = useAsync(async () => {
    const [faults, proposals, tickets, verify] = await Promise.all([api.faults(), api.proposals(), api.tickets(), api.verify()]);
    const open = proposals.find((p) => p.status === "PENDING_REVIEW") ?? null;
    const viewed = open ? (await api.proposal(open.proposal_id, engineerId)).viewed_panels.length : 0;
    return { faults, proposals, tickets, verify, open, viewed };
  }, [engineerId, live.connected]);
  const reload = state.reload;
  useEffect(() => {
    const t = setInterval(reload, 2500);
    return () => clearInterval(t);
  }, [reload]);
  const s = state.error ? null : state.data;
  const ticketed = (s?.tickets.length ?? 0) > 0;
  const proposalLink = s?.open ? `/proposals/${encodeURIComponent(s.open.proposal_id)}` : "/proposals";
  const steps = [
    { done: live.connected, title: "Connect to the live server", how: "Start the app with run.bat and keep that window open. The chip at the top right reads live.", to: null },
    { done: !!s && (s.faults.length > 0 || s.proposals.length > 0), title: "Inject a fault", how: "On the Fleet board press Inject fault, pick an aircraft and Rising strain amplitude. Watch the chart climb.", to: ["/", "Open the Fleet board"] },
    { done: !!s && s.proposals.length > 0, title: "Wait for the draft proposal", how: "The detector flags the sensor and a draft appears. The simulator then pauses so the data stays current.", to: ["/proposals", "Open Proposals"] },
    { done: ticketed || (s?.viewed ?? 0) >= 5, title: "Inspect all five kinds of evidence", how: `Open each tab (anomaly, twin, citations, logistics, reasoning) for about a second.${s?.open ? ` Inspected so far: ${s.viewed} of 5.` : ""}`, to: [proposalLink, "Open the review"] },
    { done: ticketed, title: "Sign as a licensed engineer", how: "Choose Dana Whitfield, create the demo key, then Sign and approve. Try Rohan Mehta first to see an expired licence refused.", to: [proposalLink, "Go to sign-off"] },
    { done: ticketed && !!s?.verify.ok, title: "Check the audit trail", how: "Confirm the chain reads Integrity verified and read the KPI ledger.", to: ["/audit", "Open Audit and KPIs"] },
  ];
  const next = steps.findIndex((x) => !x.done);
  const count = steps.filter((x) => x.done).length;
  return (
    <div>
      <p className="muted" role="status">{count} of {steps.length} done. Ticks update by themselves from the server's current data.</p>
      <div className="meter" aria-hidden="true"><i style={{ transform: `scaleX(${count / steps.length})` }} /></div>
      <ol className="checklist">
        {steps.map((x, i) => (
          <li key={x.title} className={`${x.done ? "done" : ""} ${i === next ? "next" : ""}`}>
            <span className={`stamp ${x.done ? "done" : ""}`} role="img" aria-label={x.done ? "done" : "not done"}>{x.done ? "✓" : i + 1}</span>
            <div><strong>{x.title}</strong>{i === next && <span className="tag-next">next</span>}<p className="muted">{x.how}</p>{x.to && <Link to={x.to[0]}>{x.to[1]}</Link>}</div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function LearnPage({ live }: { live: LiveState }) {
  const params = useAsync(api.costParams, [live.connected]);
  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ block: "start" });
  return (
    <div className="page learn">
      <h1>How AeroMRO works</h1>
      <p className="lede">AeroMRO turns an unusual sensor reading into a cited, planned draft work package, then waits for a licensed engineer. This guide lets you watch it, try it and use it. All data is synthetic and the software is not flight-certified.</p>
      <nav className="toc" aria-label="Guide sections">{SECTIONS.map(([id, label]) => <button key={id} className="tab" onClick={() => jump(id)}>{label}</button>)}</nav>

      <section id="what" className="hud hud-pad">
        <h2>What it is, and who it helps</h2>
        <div className="grid cols-3">
          <div><h3>The problem</h3><p className="muted">A fault found late can ground an aircraft. Finding the right manual task, checking it applies to that airframe, and booking parts and people takes time.</p></div>
          <div><h3>What the system does</h3><p className="muted">It watches telemetry, estimates remaining life, quotes the applicable documents, reserves resources tentatively and presents one reviewable package.</p></div>
          <div><h3>What it never does</h3><p className="muted">It does not release work on its own. No agent can create a ticket: only a verified signature from a licensed engineer can.</p></div>
        </div>
      </section>
      <section id="pipeline" className="hud hud-pad"><h2>Watch the pipeline</h2><PipelineSim /></section>
      <section id="practice" className="hud hud-pad"><h2>Use it, step by step</h2><Walkthrough live={live} /></section>
      <section id="detector" className="hud hud-pad"><h2>Try the detector</h2><DetectorLab /></section>
      <section id="signing" className="hud hud-pad"><h2>Why signing matters</h2><HashLab /></section>
      <section id="value" className="hud hud-pad"><h2>Business value</h2><ValueLab params={params.data} /></section>
      <section id="reference" className="hud hud-pad">
        <h2>Roles, terms and limits</h2>
        <div className="scroll-x"><table aria-label="Who uses which screen">
          <thead><tr><th>Role</th><th>Screen</th><th>What they decide</th></tr></thead>
          <tbody>
            <tr><td>Maintenance control</td><td><Link to="/">Fleet</Link></td><td>Which aircraft needs attention now</td></tr>
            <tr><td>Planner</td><td><Link to="/proposals">Proposals</Link></td><td>Whether parts, hangar slot and technicians work</td></tr>
            <tr><td>Certifying engineer</td><td>Review</td><td>Approve, reject or request changes, with a signature</td></tr>
            <tr><td>Quality and management</td><td><Link to="/audit">Audit and KPIs</Link></td><td>What happened, in what order, and what it may be worth</td></tr>
          </tbody>
        </table></div>
        <dl className="kv" style={{ marginTop: 16 }}>
          <dt>AOG</dt><dd>Aircraft on ground: it cannot fly until the problem is fixed.</dd>
          <dt>RUL</dt><dd>Remaining useful life, in flight cycles. p50 is the median; p05 is the conservative figure to plan around.</dd>
          <dt>CUSUM</dt><dd>A running total of small deviations, which catches slow drift that single readings miss.</dd>
          <dt>Effectivity</dt><dd>Whether a document applies to this serial number, part number and modification state.</dd>
          <dt>Tentative hold</dt><dd>A reservation that expires, or is released, unless the proposal is approved.</dd>
          <dt>Audit chain</dt><dd>A log in which each entry's hash covers the previous one, so edits show.</dd>
        </dl>
        <h3 style={{ marginTop: 16 }}>Limits</h3>
        <ul className="muted">
          <li>Every manual, regulation, part, price and sensor value is invented for the demonstration.</li>
          <li>Only the wing spar fitting has a physics model. Other components use a fixed conservative policy.</li>
          <li>The demo has no user login, and the browser signing key stands in for a hardware token.</li>
          <li>Real use would need certification, validation on real data and review by qualified compliance staff.</li>
        </ul>
        <p className="muted" style={{ marginTop: 12 }}>Project by G Sai Mani Karthik.</p>
      </section>
    </div>
  );
}

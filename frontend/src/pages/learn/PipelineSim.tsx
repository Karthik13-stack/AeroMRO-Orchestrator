import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { fmtInt } from "../../lib/format";
import type { SimRun, SimStage } from "../../lib/types";
import { Callout, SeverityBadge } from "../../components/marks";

export const NODES: { id: SimStage["stage"] | "sign"; name: string; who: string; what: string }[] = [
  { id: "anomaly", name: "Detect", who: "Deterministic detector", what: "Compares each flight with this aircraft's own baseline. No language model is involved." },
  { id: "twin", name: "Estimate", who: "Digital twin", what: "Projects crack growth and gives a median (p50) and a conservative (p05) remaining life in flight cycles." },
  { id: "tasks", name: "Cite", who: "Compliance retrieval", what: "Finds the directives and manual tasks that apply to this aircraft and quotes them with their revision." },
  { id: "draft", name: "Draft", who: "Logistics planner", what: "Holds parts, tooling, a hangar slot and technicians, then assembles a DRAFT work package." },
  { id: "verifier", name: "Check", who: "Citation check", what: "Confirms every quoted passage matches the source word for word and lists the documents left out." },
  { id: "sign", name: "Sign", who: "Licensed engineer", what: "Reviews the evidence and signs. Only then does the ticket service create a work ticket." },
];
const PACE_MS = 1100;

/** SVG fatigue curve that draws itself, from the twin stage of a run. */
function Curve({ data }: { data: Record<string, any> }) { // eslint-disable-line @typescript-eslint/no-explicit-any
  const c = data.curve as { cycles: number[]; damage_p50: number[]; damage_lo: number[]; damage_hi: number[]; threshold: number; current_cycle: number } | null;
  if (!c) return null;
  const x0 = c.cycles[0], x1 = c.cycles[c.cycles.length - 1];
  const x = (v: number) => 44 + ((v - x0) / (x1 - x0)) * 520;
  const y = (v: number) => 220 - (Math.min(v, 1.6) / 1.6) * 200;
  const line = (ys: number[]) => ys.map((v, i) => `${i ? "L" : "M"}${x(c.cycles[i]).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const band = `${line(c.damage_hi)}${[...c.damage_lo].map((v, i) => [x(c.cycles[i]), y(v)] as const).reverse().map(([px, py]) => `L${px.toFixed(1)} ${py.toFixed(1)}`).join("")}Z`;
  return (
    <svg viewBox="0 0 580 250" className="learn-chart" role="img" aria-label={`Damage index against flight cycles. Median remaining life ${fmtInt(data.rul_p50)} cycles, conservative ${fmtInt(data.rul_p05)} cycles.`}>
      <path d="M44 14V220H570" className="axis" />
      <path d={band} className="band-fill fade-in" />
      <line x1="44" x2="570" y1={y(c.threshold)} y2={y(c.threshold)} className="limit" />
      <line x1={x(c.current_cycle)} x2={x(c.current_cycle)} y1="14" y2="220" className="now" />
      <path d={line(c.damage_p50)} className="curve draw" pathLength={1} />
      <text x="50" y={y(c.threshold) - 6}>critical crack</text>
      <text x={x(c.current_cycle) + 6} y="24">now</text>
      <text x="570" y="242" textAnchor="end">flight cycles</text>
      <text x="44" y="242">damage index</text>
    </svg>
  );
}

function Detail({ node, stage }: { node: (typeof NODES)[number]; stage: SimStage | undefined }) {
  const d = stage?.data as Record<string, any> | undefined; // eslint-disable-line @typescript-eslint/no-explicit-any
  return (
    <div className="sim-detail enter" key={`${node.id}-${stage ? "data" : "idle"}`}>
      <h3>{node.name}: {node.who}</h3>
      <p className="muted">{node.what}</p>
      {!d && node.id !== "sign" && <p className="muted small">Run the simulation to see this step's real output.</p>}
      {node.id === "anomaly" && d && (
        <dl className="kv">
          <dt>Aircraft</dt><dd className="mono">{d.event.aircraft_id}</dd>
          <dt>Severity</dt><dd><SeverityBadge severity={d.event.severity} /></dd>
          <dt>Flight</dt><dd className="mono">{d.event.flight_index} ({String(d.event.phase).toLowerCase()})</dd>
          <dt>Observed / baseline</dt><dd className="mono">{(d.event.observed_mean / d.event.baseline_mean).toFixed(3)}</dd>
          <dt>CUSUM score</dt><dd className="mono">{d.event.score.toFixed(1)}</dd>
        </dl>
      )}
      {node.id === "twin" && d && (
        <>
          <div className="row" style={{ gap: 32 }}>
            <div><span className="muted small">Conservative (p05)</span><div className="bigstat">{fmtInt(d.rul_p05)} <small>cycles</small></div></div>
            <div><span className="muted small">Median (p50)</span><div className="bigstat">{fmtInt(d.rul_p50)} <small>cycles</small></div></div>
          </div>
          <Curve data={d} />
        </>
      )}
      {node.id === "tasks" && d && (
        <ul className="plain">
          {d.tasks.map((t: any, i: number) => ( // eslint-disable-line @typescript-eslint/no-explicit-any
            <li key={t.task_id} className="enter" style={{ animationDelay: `${i * 90}ms` }}>
              <strong className="mono">{t.kind}</strong> {t.title}
              <div className="muted small mono">{t.citations.map((c: any) => `${c.doc_id} rev ${c.revision}`).join(" · ")}</div>{/* eslint-disable-line @typescript-eslint/no-explicit-any */}
            </li>
          ))}
        </ul>
      )}
      {node.id === "draft" && d && (
        <dl className="kv">
          <dt>Status</dt><dd><span className="stamp-draft">DRAFT</span></dd>
          <dt>Proposal</dt><dd className="mono">{d.proposal_id} (temporary, discarded)</dd>
          <dt>Hangar slot</dt><dd className="mono">{d.slot ? `${d.slot.bay}, ${String(d.slot.start).replace("T", " ").slice(0, 16)} UTC` : "none available"}</dd>
          <dt>Open issues</dt><dd>{d.open_issues.length ? d.open_issues.join("; ") : "none"}</dd>
        </dl>
      )}
      {node.id === "verifier" && d && (
        <>
          <p><span className="bigstat">{d.supported} / {d.checked}</span> <span className="muted">quotes match their source</span></p>
          <div className="meter" role="img" aria-label={`${Math.round(d.score * 100)} percent of quotes match`}><i style={{ transform: `scaleX(${d.score})` }} /></div>
          <details><summary>{d.removed.length} document(s) left out</summary>
            <ul>{d.removed.map((r: any, i: number) => <li key={i} className="small"><span className="mono">{r.doc_id} rev {r.revision}</span>: {r.reason}</li>)}</ul>{/* eslint-disable-line @typescript-eslint/no-explicit-any */}
          </details>
        </>
      )}
      {node.id === "sign" && <p>A simulation always stops before this step. To sign a real (synthetic) draft, <Link to="/">inject a fault on the Fleet board</Link> and open the proposal it creates.</p>}
    </div>
  );
}

export default function PipelineSim() {
  const [run, setRun] = useState<SimRun | null>(null);
  const [shown, setShown] = useState(0);
  const [selected, setSelected] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  // reveal one finished stage at a time so each can be read
  const available = run?.stages.length ?? 0;
  useEffect(() => {
    if (shown >= available) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const t = setTimeout(() => {
      if (follow) setSelected(shown);
      setShown(shown + 1);
    }, shown === 0 || reduced ? 0 : PACE_MS);
    return () => clearTimeout(t);
  }, [shown, available, follow]);

  const start = async () => {
    setBusy(true); setError(null); setRun(null); setShown(0); setSelected(0); setFollow(true);
    try {
      const { run_id } = await api.simStart();
      for (let i = 0; i < 300 && alive.current; i++) {
        const r = await api.simRun(run_id);
        if (!alive.current) return;
        setRun(r);
        if (r.status !== "RUNNING") {
          if (r.status === "FAILED") setError(r.error ?? "the simulation failed");
          return;
        }
        await new Promise((res) => setTimeout(res, 350));
      }
      setError("the simulation did not finish in time");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  const playing = busy || (run !== null && shown < available);
  return (
    <div>
      <div className="row spread">
        <p className="muted">Runs the real pipeline on temporary data. It creates no ticket, signature or audit entry. Steps are paced so you can follow them.</p>
        <button className="btn primary" onClick={start} disabled={playing}>{playing ? "Running…" : run ? "Run again" : "Run simulation"}</button>
      </div>
      {error && <Callout kind="bad" title="Simulation unavailable: ">{error}</Callout>}
      <ol className="pipeline">
        {NODES.map((n, i) => {
          const done = i < shown;
          const active = playing && i === shown;
          return (
            <li key={n.id} className={`${done ? "done" : ""} ${active ? "active" : ""}`}>
              <button aria-pressed={selected === i} onClick={() => { setSelected(i); setFollow(false); }}>
                <span className="node mono">{done ? "✓" : i + 1}</span>
                <span className="name">{n.name}</span>
                <span className="muted small">{n.who}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <p className="sr-status" role="status" aria-live="polite">{shown ? run?.stages[shown - 1]?.summary : ""}</p>
      <Detail node={NODES[selected]} stage={selected < shown ? run?.stages[selected] : undefined} />
    </div>
  );
}

import { useMemo } from "react";
import { describeStep, fmtInt, fmtNum, groupSteps } from "../../lib/format";
import type { AuditStep, Evidence, Task } from "../../lib/types";
import Plot from "../../components/Plot";
import { Callout, SeverityBadge } from "../../components/marks";

const SIGNAL = { strain_amp: "strain amplitude", hyd_press: "hydraulic pressure", gbox_vib: "gearbox vibration" } as Record<string, string>;
const fmtTime = (iso: string) => iso.replace("T", " ").replace("Z", " UTC").slice(0, 20);

export function AnomalyTab({ ev }: { ev: Evidence["anomaly"] }) {
  const dev = ((ev.observed_mean - ev.baseline_mean) / ev.baseline_mean) * 100;
  return (
    <div>
      <p className="muted">Found by the deterministic hot path (rolling z-score, EWMA and CUSUM against this aircraft's own baseline for this flight phase). No language model was involved.</p>
      <dl className="kv">
        <dt>Aircraft</dt><dd>{ev.aircraft_id}</dd>
        <dt>Component</dt><dd className="mono">{ev.component_id}</dd>
        <dt>Signal</dt><dd>{SIGNAL[ev.channel] ?? ev.channel}, flight phase {ev.phase.toLowerCase()}</dd>
        <dt>Severity</dt><dd><SeverityBadge severity={ev.severity} /></dd>
        <dt>Detected at</dt><dd>flight {ev.flight_index} ({fmtTime(ev.detected_at)})</dd>
        <dt>Observed vs baseline</dt><dd className="mono">{fmtNum(ev.observed_mean, 3)} vs {fmtNum(ev.baseline_mean, 3)} ({dev >= 0 ? "+" : ""}{fmtNum(dev, 1)} %)</dd>
        <dt>CUSUM score</dt><dd className="mono">{fmtNum(ev.score, 1)}</dd>
        <dt>Window z-score / EWMA</dt><dd className="mono">{fmtNum(ev.z, 2)} / {fmtNum(ev.ewma, 2)}</dd>
      </dl>
    </div>
  );
}

export function TwinTab({ twin }: { twin: Evidence["twin"] }) {
  const { rul, curve } = twin;
  const plot = useMemo(() => {
    if (!curve) return null;
    const now = curve.current_cycle;
    const p05x = now + rul.p05_cycles;
    const p50x = now + rul.p50_cycles;
    const x0 = now - Math.min(now, 0.4 * rul.p50_cycles);
    const x1 = now + 1.25 * rul.p50_cycles;
    const data = [
      { x: curve.cycles, y: curve.damage_hi, type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip" },
      { x: curve.cycles, y: curve.damage_lo, type: "scatter", mode: "lines", line: { width: 0 }, fill: "tonexty", fillcolor: "rgba(237,237,237,0.12)", hoverinfo: "skip" },
      { x: curve.cycles, y: curve.damage_p50, type: "scatter", mode: "lines", line: { color: "#ededed", width: 2.4 }, hovertemplate: "cycle %{x:.0f}<br>damage %{y:.2f}<extra>median</extra>" },
      { x: [x0, x1], y: [curve.threshold, curve.threshold], type: "scatter", mode: "lines", line: { color: "#ef6a6e", width: 2 }, hoverinfo: "skip" },
    ];
    const layout = {
      xaxis: { range: [x0, x1], title: { text: "flight cycles", font: { size: 11, color: "#a1a1a6" } } },
      yaxis: { range: [0, 1.6], title: { text: "damage index (1.0 = critical crack)", font: { size: 11, color: "#a1a1a6" } } },
      shapes: [
        { type: "line", x0: now, x1: now, y0: 0, y1: 1.6, line: { color: "#ededed", width: 1.5 } },
        { type: "line", x0: p05x, x1: p05x, y0: 0, y1: 1.0, line: { color: "#f2a93b", width: 1.5, dash: "dot" } },
        { type: "line", x0: p50x, x1: p50x, y0: 0, y1: 1.0, line: { color: "#ededed", width: 1.5, dash: "dot" } },
      ],
      annotations: [
        { x: now, y: 1.55, text: "Now", showarrow: false, xanchor: "left", font: { size: 11, color: "#ededed" } },
        { x: p05x, y: 0.3, text: "p05 conservative", showarrow: false, xanchor: "right", font: { size: 11, color: "#f2a93b" } },
        { x: p50x, y: 0.12, text: "p50 median", showarrow: false, xanchor: "left", font: { size: 11, color: "#ededed" } },
        { x: x1, y: curve.threshold + 0.06, text: "critical threshold", showarrow: false, xanchor: "right", font: { size: 11, color: "#ef6a6e" } },
      ],
    };
    return { data, layout };
  }, [curve, rul]);
  return (
    <div>
      <div className="row" style={{ gap: 32 }}>
        <div><span className="muted">Conservative remaining life (p05)</span><div className="bigstat"><span className="under">{fmtInt(rul.p05_cycles)}</span> <small>cycles</small></div></div>
        <div><span className="muted">Median (p50)</span><div className="bigstat">{fmtInt(rul.p50_cycles)}</div></div>
        <div><span className="muted">Damage index</span><div className="bigstat">{fmtNum(rul.damage_index, 2)}</div></div>
        <div><span className="muted">Model</span><div className="mono">{rul.model_version}</div></div>
      </div>
      {rul.ood_flag && (
        <Callout kind="warn" title="Outside the validated range: conservative fallback. ">
          {rul.conservative_recommendation}
          {rul.ood_reasons.length > 0 && <ul>{rul.ood_reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
        </Callout>
      )}
      {plot ? (
        <>
          <Plot data={plot.data} layout={plot.layout} height={340} label="Fatigue curve: damage index versus flight cycles with median, 5 to 95 percent band, critical threshold, current cycle and p05 and p50 crossing markers" />
          <p className="muted" style={{ fontSize: 14 }}>The curve before "Now" is a reconstruction from the reduced-order model, not measured data. The shaded band is the 5-95 % range of the ensemble.{curve?.fallback ? " The band shown is the fallback range from the reduced-order model." : ""}</p>
        </>
      ) : <p className="muted">No physics model exists for this component type, so no fatigue curve is drawn. A fixed conservative inspection interval applies.</p>}
    </div>
  );
}

export function TaskCard({ t }: { t: Task }) {
  const tick = (ok: boolean, label: string) => <span className="mono" style={{ color: ok ? "var(--ok)" : "var(--warning)" }}>{ok ? "✓" : "✗"} {label}</span>;
  return (
    <article className="hud hud-pad" style={{ marginBottom: 16 }}>
      <div className="row spread"><h3 style={{ margin: 0 }}><span className="mono">{t.kind}</span> {t.doc_id}: {t.title}</h3>{t.interval_cycles && <span className="mono">{fmtInt(t.interval_cycles)} FC</span>}</div>
      <div className="row" style={{ margin: "8px 0" }} aria-label="Applicability checks">{tick(t.applicability.msn_ok, "MSN in effectivity")}{tick(t.applicability.part_number_ok, "part number")}{tick(t.applicability.mod_status_ok, "mod status")}</div>
      <p className="muted" style={{ fontSize: 14 }}>{t.applicability.details}</p>
      {t.citations.map((c) => (
        <figure key={c.chunk_id} style={{ margin: 0 }}>
          <blockquote className="quote">{c.text}</blockquote>
          <figcaption className="muted mono">{c.doc_id} · revision {c.revision} · {c.chunk_id}</figcaption>
        </figure>
      ))}
    </article>
  );
}

export function CitationsTab({ cit }: { cit: Evidence["citations"] }) {
  return (
    <div>
      <p className="muted">Every task cites the source passage verbatim, with its document revision and an applicability check against this aircraft (MSN, part number, modification status). All documents are synthetic.</p>
      {cit.tasks.map((t) => <TaskCard key={t.task_id} t={t} />)}
      {cit.set_aside.length > 0 && (
        <details><summary>{cit.set_aside.length} document(s) set aside (superseded or not applicable)</summary>
          <ul>{cit.set_aside.map((a, i) => <li key={i}><span className="mono">{a.doc_id} rev {a.revision}</span>: {a.reason}</li>)}</ul></details>
      )}
      <details><summary>{cit.queries.length} search queries used</summary><ul>{cit.queries.map((q) => <li key={q} className="mono">{q}</li>)}</ul></details>
    </div>
  );
}

export function LogisticsTab({ lg }: { lg: Evidence["logistics"] }) {
  return (
    <div>
      {lg.open_issues.length > 0 && (
        <Callout kind="bad" title={`${lg.open_issues.length} open issue(s) the reviewer must resolve:`}>
          <ul>{lg.open_issues.map((i) => <li key={i}>{i}</li>)}</ul>
        </Callout>
      )}
      <Callout kind="warn">All reservations below are <strong>tentative holds</strong> that expire after {fmtNum(lg.hold_ttl_s / 3600, 0)} h and are released if the proposal is rejected. Nothing is committed to the ERP before a signed approval.</Callout>
      <div className="grid cols-2">
        <section><h3>Hangar slot</h3>{lg.slot ? <p className="mono">{lg.slot.bay}<br />{fmtTime(lg.slot.start)}<br />to {fmtTime(lg.slot.end)}</p> : <p className="muted">None available.</p>}</section>
        <section><h3>Technicians</h3>{lg.technicians.length ? lg.technicians.map((t) => <p key={t.tech_id}><strong>{t.name}</strong> <span className="mono">{t.tech_id}</span><br /><span className="muted">{t.certifications.join(", ")} · {fmtNum(t.hours, 0)} h</span></p>) : <p className="muted">None assigned.</p>}</section>
        <section><h3>Parts</h3>{lg.parts.length ? lg.parts.map((p) => <p key={p.part_number}><span className="mono">{p.part_number}</span> × {p.qty} {p.contingent && <span className="sev CAUTION">contingent spare</span>}<br /><span className="muted">{p.description} · {p.location}</span></p>) : <p className="muted">None.</p>}</section>
        <section><h3>Tooling</h3>{lg.tools.length ? lg.tools.map((t) => <p key={t.tool_id} className="mono">{t.tool_id}</p>) : <p className="muted">None.</p>}</section>
      </div>
      <h3>Safety clearances</h3>
      <ul>{lg.safety.map((s) => <li key={s}>{s}</li>)}</ul>
      <h3>Rationale</h3>
      <p>{lg.rationale}</p>
    </div>
  );
}

function StepLine({ s, alert }: { s: AuditStep; alert?: boolean }) {
  return <li style={{ padding: "3px 0", color: alert ? "var(--caution)" : undefined }}><span className="muted mono">#{s.seq}</span> {describeStep(s)}</li>;
}

export function ReasoningTab({ r }: { r: Evidence["reasoning"] }) {
  const stages = useMemo(() => groupSteps(r.steps), [r.steps]);
  return (
    <div>
      <p className="muted">The agents' recorded steps, grouped by stage. Routine steps are folded; validation retries, refusals and supersessions are always shown. Each step is hash-chained in the audit log.</p>
      <div className="timeline-cap" tabIndex={0} aria-label="Reasoning path timeline">
        {stages.map((st) => (
          <section key={st.agent} style={{ marginBottom: 16 }}>
            <h3 style={{ textTransform: "capitalize", marginBottom: 4 }}>{st.agent}</h3>
            <div className="muted" style={{ marginBottom: 6 }}>{st.headline}</div>
            {st.alerts.length > 0 && <ul style={{ margin: 0, paddingLeft: 20 }}>{st.alerts.map((s) => <StepLine key={s.seq} s={s} alert />)}</ul>}
            {st.routine.length > 0 && <details><summary>{st.routine.length} routine step(s)</summary><ul style={{ margin: 0, paddingLeft: 20 }}>{st.routine.map((s) => <StepLine key={s.seq} s={s} />)}</ul></details>}
          </section>
        ))}
      </div>
      <p className="muted mono" style={{ fontSize: 12 }}>chain head at compile time: {r.head_hash.slice(0, 16)}…</p>
    </div>
  );
}

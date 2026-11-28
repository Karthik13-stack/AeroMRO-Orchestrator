import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { fmtNum, fmtUsd } from "../lib/format";
import type { LiveState } from "../hooks/useLive";
import type { AuditStep, CostParam, Kpis } from "../lib/types";
import { useAsync } from "../hooks/useAsync";
import { Callout, ErrorNote, Loading } from "../components/marks";

const PAGE = 40;

function Ledger({ k }: { k: Kpis }) {
  const rows: [string, string, string][] = [
    ["AOG events avoided", fmtNum(k.aog_events_avoided, 2), "Σ p(severity) over tickets issued. p is the assumed probability the issue would have become an unplanned AOG if ignored."],
    ["AOG hours avoided", fmtNum(k.aog_hours_avoided, 1) + " h", "Σ p × max(0, unplanned AOG hours − planned slot hours)"],
    ["Gross AOG cost avoided", fmtUsd(k.gross_aog_cost_avoided), "AOG hours avoided × AOG cost per hour"],
    ["Planned maintenance cost", fmtUsd(k.planned_cost), "Σ (slot hours × technicians × labour rate + parts cost per ticket)"],
    ["Cost saved", fmtUsd(k.cost_saved), "Gross AOG cost avoided − planned maintenance cost"],
    ["Flight hours saved", fmtNum(k.flight_hours_saved, 1) + " FH", "AOG hours avoided × flight hours per day ÷ 24"],
    ["Cost saved per flight hour saved", k.flight_hours_saved > 0 ? fmtUsd(k.cost_saved_per_flight_hour_saved) : "n/a", "Cost saved ÷ flight hours saved"],
  ];
  return (
    <div className="scroll-x"><table aria-label="KPI ledger">
      <thead><tr><th>KPI</th><th>Value</th><th>Formula</th></tr></thead>
      <tbody>{rows.map(([a, b, c]) => <tr key={a}><td>{a}</td><td className="mono">{b}</td><td className="muted">{c}</td></tr>)}</tbody>
    </table></div>
  );
}

function Assumptions({ params, onApply }: { params: CostParam[]; onApply: (v: Record<string, number>) => Promise<void> }) {
  const [vals, setVals] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setVals(Object.fromEntries(params.map((p) => [p.name, String(p.value)]))), [params]);
  const submit = async () => {
    setErr(null);
    try { await onApply(Object.fromEntries(Object.entries(vals).map(([k, v]) => [k, Number(v)]))); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };
  return (
    <div>
      <div className="grid cols-3">
        {params.map((p) => (
          <div key={p.name}>
            <label htmlFor={`p-${p.name}`}>{p.name.replace(/_/g, " ")} ({p.unit})</label>
            <input id={`p-${p.name}`} inputMode="decimal" value={vals[p.name] ?? ""} onChange={(e) => setVals({ ...vals, [p.name]: e.target.value })} style={{ width: "100%" }} />
            <span className="muted" style={{ fontSize: 12 }}>{p.description}</span>
          </div>
        ))}
      </div>
      {err && <Callout kind="bad">{err}</Callout>}
      <div style={{ marginTop: 12 }}><button className="btn primary" onClick={submit}>Recalculate</button></div>
    </div>
  );
}

export default function AuditPage({ live }: { live: LiveState }) {
  const kpis = useAsync(api.kpis, [live.proposalTick, live.connected]);
  const params = useAsync(api.costParams, []);
  const verify = useAsync(api.verify, [live.proposalTick, live.anomalyTick, live.connected]);
  const [steps, setSteps] = useState<AuditStep[]>([]);
  const [total, setTotal] = useState(0);
  const [filter, setFilter] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);

  const loadMore = async (reset = false) => {
    setLoadingMore(true);
    try {
      const page = await api.audit(reset ? Math.min(500, Math.max(PAGE, steps.length)) : PAGE, reset ? 0 : steps.length);
      setTotal(page.total);
      setSteps((s) => (reset ? page.steps : [...s, ...page.steps]));
    } finally { setLoadingMore(false); }
  };
  // the chain grows while the server runs: refresh on live events, keeping however many rows are already open
  useEffect(() => { void loadMore(true); /* eslint-disable-next-line */ }, [live.proposalTick, live.anomalyTick, live.connected]);
  const shown = useMemo(() => steps.filter((s) => !filter || `${s.agent} ${s.kind} ${s.run_id ?? ""}`.toLowerCase().includes(filter.toLowerCase())), [steps, filter]);
  const v = verify.data;

  return (
    <div className="page">
      <h1>Audit and KPIs</h1>
      <section className="hud hud-pad" style={{ marginBottom: 16 }} aria-labelledby="kpi-h">
        <h2 id="kpi-h">KPI ledger</h2>
        <Callout kind="warn">These are <strong>illustrative counterfactual estimates</strong> driven by the editable assumptions below, not measurements. {kpis.data ? `${kpis.data.tickets} ticket(s) so far.` : ""}</Callout>
        {kpis.loading && !kpis.data ? <Loading what="KPIs" /> : kpis.error ? <ErrorNote error={kpis.error} /> : kpis.data && <Ledger k={kpis.data} />}
        <h3 style={{ marginTop: 20 }}>Assumptions (fleet cost parameters)</h3>
        {params.data && <Assumptions params={params.data} onApply={async (vals) => { await api.putCostParams(vals); params.reload(); kpis.reload(); }} />}
      </section>

      <section className="hud hud-pad" aria-labelledby="audit-h">
        <div className="row spread">
          <h2 id="audit-h" style={{ margin: 0 }}>Audit chain</h2>
          <div className="row">
            {v && (v.ok ? <span className="chip ok" role="status">✓ Integrity verified · {v.checked} steps</span>
              : <span className="chip bad" role="alert">✗ Chain broken at step {v.broken_at}: {v.reason}</span>)}
            <button className="btn small" onClick={() => { verify.reload(); void loadMore(true); }}>Verify now</button>
          </div>
        </div>
        <p className="muted">Append-only; each step's hash covers the previous step's hash. Truncating the tail of the chain cannot be detected without external anchoring of the head hash (see PRODUCTION_HARDENING.md).</p>
        <label htmlFor="audit-filter">Filter by agent or kind</label>
        <input id="audit-filter" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="e.g. gate, logistics, rag_verify" />
        <div className="scroll-x" style={{ marginTop: 12 }}>
          <table aria-label="Audit chain">
            <thead><tr><th>#</th><th>Time (UTC)</th><th>Agent</th><th>Step</th><th>Hash</th><th>Previous</th></tr></thead>
            <tbody>
              {shown.map((s) => (
                <tr key={s.seq}><td className="mono">{s.seq}</td><td className="mono">{s.ts.slice(0, 19).replace("T", " ")}</td><td>{s.agent}</td><td>{s.kind.replace(/_/g, " ")}</td>
                  <td className="mono">{s.step_hash.slice(0, 12)}</td><td className="mono muted">{(s.prev_hash ?? "").slice(0, 12)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="row spread" style={{ marginTop: 12 }}>
          <span className="muted">Showing {shown.length} of {total} steps (newest first)</span>
          {steps.length < total && <button className="btn small" disabled={loadingMore} onClick={() => loadMore()}>Show more</button>}
        </div>
      </section>
    </div>
  );
}
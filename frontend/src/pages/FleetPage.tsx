import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CHANNELS, channelSeverity, deviation, fmtDeviation, mergeSeries, SIGNAL_NAMES, type ChannelId } from "../lib/fleet";
import { api } from "../lib/api";
import { groupAnomalies, tickDecimals } from "../lib/format";
import type { SeriesPoint, Severity, Telemetry } from "../lib/types";
import { useAsync } from "../hooks/useAsync";
import type { LiveState } from "../hooks/useLive";
import Plot from "../components/Plot";
import Modal from "../components/Modal";
import ViewerBoundary from "../components/ViewerBoundary";
import { Callout, ErrorNote, Loading, SeverityBadge } from "../components/marks";

const AircraftViewer = lazy(() => import("../components/AircraftViewer"));
const SEVERITY_LINE: Record<Severity, string> = { ADVISORY: "#7fb0d6", CAUTION: "#f2a93b", WARNING: "#ef6a6e" };
const WINDOWS = [{ n: 60, label: "60 flights" }, { n: 150, label: "150 flights" }, { n: 400, label: "All" }];

function ChannelChart({ channel, title, tel, aircraft, live, span, severity }: { channel: ChannelId; title: string; tel: Telemetry; aircraft: string; live: LiveState; span: number; severity: Severity | null }) {
  const ch = tel.series[channel];
  const livePts = live.points[`${aircraft}|${channel}`];
  const { data, layout } = useMemo(() => {
    const own = mergeSeries(ch?.own ?? [], livePts).slice(-span);
    const from = own.length ? own[0][0] : 0;
    const decimals = tickDecimals(own.map((p) => p[1]));
    const traces: unknown[] = Object.entries(ch?.others ?? {}).map(([ac, pts]) => {
      const m = mergeSeries(pts, live.points[`${ac}|${channel}`]).filter((p) => p[0] >= from);
      return { x: m.map((p) => p[0]), y: m.map((p) => p[1]), name: ac, type: "scatter", mode: "lines", line: { color: "rgba(161,161,166,0.28)", width: 1 }, hoverinfo: "skip" };
    });
    traces.push({ x: own.map((p) => p[0]), y: own.map((p) => p[1]), type: "scatter", mode: "lines", line: { color: severity ? SEVERITY_LINE[severity] : "#ededed", width: 2.2 }, name: aircraft, hovertemplate: `flight %{x}<br>%{y:.${Math.max(decimals, 3)}f}<extra>${aircraft}</extra>` });
    return {
      data: traces,
      layout: {
        hovermode: "closest", uirevision: `${aircraft}|${channel}|${span}`,
        yaxis: { tickformat: `.${decimals}f`, title: { text: "reading / baseline", font: { size: 11, color: "#a1a1a6" } } },
        xaxis: { title: { text: "flight", font: { size: 11, color: "#a1a1a6" } } },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 1, y1: 1, line: { color: "rgba(237,237,237,0.35)", width: 1, dash: "dot" } }],
      },
    };
  }, [ch, livePts, live.points, channel, aircraft, span, severity]);
  return <Plot data={data} layout={layout} height={300} label={`${title} for ${aircraft}, reading divided by baseline, other aircraft shown faintly`} />;
}

const latest = (tel: Telemetry | null, live: LiveState, aircraft: string, channel: string): SeriesPoint | undefined =>
  live.points[`${aircraft}|${channel}`]?.at(-1)
    ?? (tel?.aircraft_id === aircraft ? tel.series[channel]?.own : tel?.series[channel]?.others[aircraft])?.at(-1); // history covers paused periods

export default function FleetPage({ live }: { live: LiveState }) {
  const aircraft = useAsync(api.aircraft, [live.anomalyTick, live.proposalTick, live.connected]);
  const [sel, setSel] = useState("AC-001");
  const [channel, setChannel] = useState<ChannelId>("strain_amp");
  const [span, setSpan] = useState(150);
  const tel = useAsync(() => api.telemetry(sel), [sel, live.connected]);
  const events = useAsync(() => api.anomalies(300), [live.anomalyTick, live.connected]);
  const proposals = useAsync(api.proposals, [live.proposalTick, live.connected]);
  const sim = useAsync(api.sim, [live.proposalTick, live.connected]);
  const [modal, setModal] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [injected, setInjected] = useState<string | null>(null);

  const reloadSim = sim.reload;
  useEffect(() => {
    const t = setInterval(reloadSim, 2000);
    return () => clearInterval(t);
  }, [reloadSim]);

  const flight = live.flight ?? sim.data?.flight ?? 0;
  const open = (proposals.data ?? []).filter((p) => p.status === "PENDING_REVIEW");
  const groups = useMemo(() => groupAnomalies(events.data ?? []), [events.data]);
  const severityOf = (ac: string, ch: ChannelId) => channelSeverity(ac, ch, events.data ?? [], open, flight);
  const shownTel = tel.data?.aircraft_id === sel ? tel.data : null;
  const current = CHANNELS.find((c) => c.id === channel)!;
  const openFor = (ac: string, ch: ChannelId) => open.find((p) => p.component_id === `${ac}-${CHANNELS.find((c) => c.id === ch)!.suffix}`);

  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(label);
    setError(null);
    try {
      await fn();
      sim.reload(); tel.reload(); events.reload(); aircraft.reload(); proposals.reload();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally { setBusy(null); }
  };
  const inject = async (ac: string, kind: string) => {
    setModal(false);
    const ch: ChannelId = kind === "hydraulic_drift" ? "hyd_press" : "strain_amp";
    if (await act("inject", async () => { await api.injectFault(ac, kind); await api.simResume(); })) {
      setSel(ac); setChannel(ch);
      setInjected(`Fault injected on ${ac}. Watch the ${SIGNAL_NAMES[ch]} reading: the detector flags it, then a draft proposal appears.`);
    }
  };

  return (
    <div className="page">
      <div className="row spread head">
        <div>
          <h1>Fleet board</h1>
          <p className="muted">Hot path: deterministic detection per aircraft, channel and phase. No LLM involved. Synthetic telemetry.</p>
        </div>
        <div className="row" role="group" aria-label="Simulator controls">
          {sim.data?.paused
            ? <button className="btn small" disabled={!!busy} onClick={() => act("resume", api.simResume)}>Resume</button>
            : <button className="btn small" disabled={!!busy} onClick={() => act("pause", api.simPause)}>Pause</button>}
          <button className="btn small" disabled={!!busy} onClick={() => act("step", () => api.simStep(5))}>Advance 5 flights</button>
          <button className="btn small pri" disabled={!!busy} onClick={() => setModal(true)}>Inject fault</button>
        </div>
      </div>

      {sim.data?.paused && (
        <Callout title="Simulator paused: ">
          {sim.data.paused_reason?.includes("awaiting review") && proposals.data && open.length === 0
            ? "the proposal it was waiting for has been decided."
            : `${sim.data.paused_reason ?? "paused"}.`} Telemetry is frozen. Press Resume to continue.
        </Callout>
      )}
      {open.length > 0 && (
        <Callout kind="warn" title={`${open.length} draft proposal${open.length > 1 ? "s" : ""} awaiting signature: `}>
          {open.map((p) => <Link key={p.proposal_id} className="inline-link" to={`/proposals/${encodeURIComponent(p.proposal_id)}`}>Review {p.aircraft_id} {p.component_label} ({p.severity})</Link>)}
        </Callout>
      )}
      {injected && open.length === 0 && <Callout kind="ok">{injected}</Callout>}
      {error && <Callout kind="bad">{error}</Callout>}
      {aircraft.error && <ErrorNote error={aircraft.error} />}

      <div className="fleet" role="tablist" aria-label="Aircraft">
        {(aircraft.data ?? []).map((a) => (
          <button key={a.aircraft_id} role="tab" aria-selected={sel === a.aircraft_id} className="card" onClick={() => setSel(a.aircraft_id)}>
            <span className="row spread"><strong className="mono">{a.aircraft_id}</strong>{a.worst_severity ? <SeverityBadge severity={a.worst_severity} /> : <span className="muted small">no open draft</span>}</span>
            <span className="muted small mono">strain {fmtDeviation(deviation(latest(tel.data, live, a.aircraft_id, "strain_amp")))}</span>
            <span className="muted small">{a.faults.length ? `${a.faults.length} injected fault${a.faults.length > 1 ? "s" : ""}` : `MSN ${a.msn}`}</span>
          </button>
        ))}
      </div>

      <div className="tiles" role="group" aria-label={`Live readings for ${sel}`}>
        {CHANNELS.map((c) => {
          const point = latest(shownTel, live, sel, c.id);
          const severity = severityOf(sel, c.id);
          return (
            <button key={c.id} className={`tile ${severity ?? ""}`} aria-pressed={channel === c.id} onClick={() => setChannel(c.id)}>
              <span className="muted small">{c.short}</span>
              <span className="value mono" data-testid={`value-${c.id}`}>{fmtDeviation(deviation(point))}</span>
              <span className="row spread small">
                <span className="muted mono">vs baseline{point ? ` · flight ${point[0]}` : ""}</span>
                {severity ? <SeverityBadge severity={severity} /> : <span className="muted">nominal</span>}
              </span>
            </button>
          );
        })}
      </div>

      <div className="split">
        <div className="grid">
          <section className="hud hud-pad" aria-label={current.title}>
            <div className="row spread">
              <h2>{current.title}</h2>
              <div className="row" role="group" aria-label="Chart range">
                {WINDOWS.map((w) => <button key={w.n} className="tab" aria-pressed={span === w.n} onClick={() => setSpan(w.n)}>{w.label}</button>)}
              </div>
            </div>
            <p className="muted small mono">{sel}-{current.suffix} · other aircraft shown faintly · drag to zoom, double-click to reset</p>
            {tel.error ? <ErrorNote error={tel.error} /> : !shownTel ? <Loading what="telemetry" />
              : <ChannelChart channel={channel} title={current.title} tel={shownTel} aircraft={sel} live={live} span={span} severity={severityOf(sel, channel)} />}
          </section>

          <section className="hud hud-pad" aria-label="Aircraft diagram">
            <h2>Where on the aircraft</h2>
            <p className="muted small">Drag to rotate. Select a marker (or a button below) to chart that sensor. Marker colour follows the live severity.</p>
            <ViewerBoundary>
              <Suspense fallback={<Loading what="3D view" />}>
                <AircraftViewer aircraftId={sel} selected={channel} onSelect={setChannel}
                  severity={{ strain_amp: severityOf(sel, "strain_amp"), hyd_press: severityOf(sel, "hyd_press"), gbox_vib: severityOf(sel, "gbox_vib") }} />
              </Suspense>
            </ViewerBoundary>
            <div className="row">
              {CHANNELS.map((c) => <button key={c.id} className="tab" aria-pressed={channel === c.id} onClick={() => setChannel(c.id)}>{c.short}: {severityOf(sel, c.id) ?? "nominal"}</button>)}
            </div>
          </section>
        </div>

        <aside className="hud hud-pad feed" aria-label="Anomaly feed">
          <h2>Anomaly feed</h2>
          {groups.length === 0 && <p className="muted">No anomalies. Use "Inject fault" to start a demo scenario.</p>}
          <ul>
            {groups.slice(0, 14).map((g) => {
              const ch = g.channel as ChannelId;
              const draft = openFor(g.aircraft_id, ch);
              return (
                <li key={g.key}>
                  <button className="feed-item" onClick={() => { setSel(g.aircraft_id); setChannel(ch); }}>
                    <span className="row spread"><strong>{g.aircraft_id} · {SIGNAL_NAMES[g.channel] ?? g.channel}</strong><SeverityBadge severity={g.severity} /></span>
                    <span className="muted mono small">since flight {g.since_flight}, latest {g.latest_flight}, peak score {g.peak_score.toFixed(1)}</span>
                  </button>
                  {draft && <Link className="inline-link small" to={`/proposals/${encodeURIComponent(draft.proposal_id)}`}>Open draft proposal</Link>}
                </li>
              );
            })}
          </ul>
        </aside>
      </div>

      {modal && <FaultModal aircraft={sim.data?.aircraft ?? []} defaultAc={sel} onClose={() => setModal(false)} onInject={inject} />}
    </div>
  );
}

function FaultModal({ aircraft, defaultAc, onClose, onInject }: { aircraft: string[]; defaultAc: string; onClose: () => void; onInject: (ac: string, kind: string) => void }) {
  const [ac, setAc] = useState(defaultAc);
  const [kind, setKind] = useState("strain_amplitude");
  return (
    <Modal title="Inject fault" onClose={onClose}>
      <p className="muted">Starts a synthetic degradation in the simulator and resumes it. The detector will find it and the agents will draft a work package (never a ticket).</p>
      <label htmlFor="fault-ac">Aircraft</label>
      <select id="fault-ac" value={ac} onChange={(e) => setAc(e.target.value)}>{aircraft.map((a) => <option key={a}>{a}</option>)}</select>
      <label htmlFor="fault-kind" style={{ marginTop: 12 }}>Fault</label>
      <select id="fault-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="strain_amplitude">Rising strain amplitude (wing spar fitting)</option>
        <option value="hydraulic_drift">Hydraulic pressure drift</option>
      </select>
      <div className="row" style={{ marginTop: 20, justifyContent: "flex-end" }}>
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn primary" onClick={() => onInject(ac, kind)}>Inject</button>
      </div>
    </Modal>
  );
}

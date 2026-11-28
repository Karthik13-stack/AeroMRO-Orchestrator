import { useEffect, useMemo, useState } from "react";
import { BASELINE_SAMPLES, CUSUM_LIMITS, runDetector } from "../../lib/learn";
import { SeverityBadge } from "../../components/marks";

const FLIGHTS = 220;

function Slider({ id, label, value, min, max, step, unit, onChange }: { id: string; label: string; value: number; min: number; max: number; step: number; unit: string; onChange: (v: number) => void }) {
  return (
    <div className="slider">
      <label htmlFor={id}>{label}: <span className="mono">{value}{unit}</span></label>
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  );
}

export default function DetectorLab() {
  const [playing, setPlaying] = useState(false);
  const [flight, setFlight] = useState(BASELINE_SAMPLES + 10);
  const [faultAt, setFaultAt] = useState<number | null>(null);
  const [drift, setDrift] = useState(0.6);
  const [noise, setNoise] = useState(1);

  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => setFlight((f) => Math.min(FLIGHTS, f + 1)), 120);
    return () => clearInterval(t);
  }, [playing]);
  useEffect(() => { if (flight >= FLIGHTS) setPlaying(false); }, [flight]);

  const points = useMemo(() => runDetector(flight, faultAt, drift, noise), [flight, faultAt, drift, noise]);
  const last = points[points.length - 1];
  const first = (level: string) => points.find((p) => p.severity === level)?.flight;
  const top = Math.max(1.06, ...points.map((p) => p.value)) + 0.01;
  const bottom = Math.min(0.94, ...points.map((p) => p.value)) - 0.01;
  const x = (f: number) => 44 + (f / FLIGHTS) * 520;
  const y = (v: number) => 150 - ((v - bottom) / (top - bottom)) * 136;
  const yc = (v: number) => 130 - (Math.min(v, 60) / 60) * 116;
  const colour = last.severity ? `var(--${last.severity.toLowerCase()})` : "var(--ink)";

  return (
    <div>
      <p className="muted">An illustration that runs in your browser with the detector's real limits, on one made-up reading per flight. The first {BASELINE_SAMPLES} flights teach it what normal looks like.</p>
      <div className="row">
        <button className="btn small primary" onClick={() => { if (flight >= FLIGHTS) { setFlight(BASELINE_SAMPLES); setFaultAt(null); } setPlaying((p) => !p); }}>{playing ? "Pause" : "Play"}</button>
        <button className="btn small" onClick={() => setFlight((f) => Math.min(FLIGHTS, f + 10))} disabled={flight >= FLIGHTS}>Step 10 flights</button>
        <button className="btn small" onClick={() => setFaultAt(flight)} disabled={faultAt !== null || flight >= FLIGHTS}>Start a fault now</button>
        <button className="btn small" onClick={() => { setPlaying(false); setFlight(BASELINE_SAMPLES + 10); setFaultAt(null); }}>Reset</button>
      </div>
      <div className="grid cols-2" style={{ marginTop: 12 }}>
        <Slider id="lab-drift" label="Drift per flight once faulty" value={drift} min={0.1} max={1.5} step={0.1} unit=" %" onChange={setDrift} />
        <Slider id="lab-noise" label="Sensor noise" value={noise} min={0.2} max={4} step={0.2} unit=" %" onChange={setNoise} />
      </div>
      <p role="status">Flight <span className="mono">{last.flight}</span> · score <span className="mono">{last.cusum.toFixed(1)}</span> · {last.severity ? <SeverityBadge severity={last.severity} /> : <span className="muted">nominal</span>}
        {faultAt !== null && <span className="muted"> · fault started at flight {faultAt}{first("ADVISORY") !== undefined ? `, first flagged at ${first("ADVISORY") ?? first("CAUTION")}` : ""}</span>}</p>
      <figure>
        <figcaption className="muted small">Reading divided by baseline</figcaption>
        <svg viewBox="0 0 580 164" className="learn-chart" role="img" aria-label={`Simulated sensor reading, latest ${last.value.toFixed(3)} of baseline`}>
          <rect x="44" y="14" width={(BASELINE_SAMPLES / FLIGHTS) * 520} height="136" className="learning" />
          <text x="50" y="26">learning</text>
          <path d="M44 14V150H570" className="axis" />
          <line x1="44" x2="570" y1={y(1)} y2={y(1)} className="now" />
          {faultAt !== null && <line x1={x(faultAt)} x2={x(faultAt)} y1="14" y2="150" className="limit" />}
          <path d={points.map((p, i) => `${i ? "L" : "M"}${x(p.flight).toFixed(1)} ${y(p.value).toFixed(1)}`).join("")} className="curve" style={{ stroke: colour }} />
          <circle cx={x(last.flight)} cy={y(last.value)} r="4" style={{ fill: colour }} />
          <text x="38" y={y(1) + 4} textAnchor="end">1.0</text>
        </svg>
      </figure>
      <figure>
        <figcaption className="muted small">Accumulated evidence (CUSUM score) against the three limits</figcaption>
        <svg viewBox="0 0 580 144" className="learn-chart" role="img" aria-label={`Detector score ${last.cusum.toFixed(1)}`}>
          <path d="M44 14V130H570" className="axis" />
          {Object.entries(CUSUM_LIMITS).map(([name, v]) => (
            <g key={name}>
              <line x1="44" x2="570" y1={yc(v)} y2={yc(v)} style={{ stroke: `var(--${name.toLowerCase()})` }} className="level" />
              <text x="570" y={yc(v) - 4} textAnchor="end">{name.toLowerCase()} {v}</text>
            </g>
          ))}
          <path d={points.map((p, i) => `${i ? "L" : "M"}${x(p.flight).toFixed(1)} ${yc(p.cusum).toFixed(1)}`).join("")} className="curve" style={{ stroke: colour }} />
        </svg>
      </figure>
    </div>
  );
}

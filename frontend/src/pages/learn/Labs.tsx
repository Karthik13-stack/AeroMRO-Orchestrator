import { useEffect, useState } from "react";
import { fmtUsd, fmtNum, groupHash } from "../../lib/format";
import { ticketValue } from "../../lib/learn";
import type { CostParam, Severity } from "../../lib/types";

const ORIGINAL = "Inspect left wing spar fitting. Hangar bay 3. Technicians: 2.";

async function sha256(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Why signing a hash protects the content. */
export function HashLab() {
  const [text, setText] = useState(ORIGINAL);
  const [hashes, setHashes] = useState<{ original: string; now: string } | null>(null);
  useEffect(() => {
    let live = true;
    if (!globalThis.crypto?.subtle) return;
    Promise.all([sha256(ORIGINAL), sha256(text)]).then(([original, now]) => live && setHashes({ original, now }));
    return () => { live = false; };
  }, [text]);
  const same = hashes?.original === hashes?.now;
  return (
    <div>
      <p className="muted">An engineer signs the fingerprint (SHA-256 hash) of a proposal. Change one character below and the fingerprint changes, so the old signature no longer fits.</p>
      <label htmlFor="hash-text">Work package text</label>
      <textarea id="hash-text" value={text} onChange={(e) => setText(e.target.value)} />
      {!globalThis.crypto?.subtle && <p className="muted">Hashing needs a secure address such as localhost.</p>}
      {hashes && (
        <>
          <div className="hash enter" key={hashes.now}>{groupHash(hashes.now).map((g, i) => <span key={i} className={g === groupHash(hashes.original)[i] ? "" : "changed"}>{g}</span>)}</div>
          <p role="status" style={{ marginTop: 8 }}>{same ? "Matches the signed original." : "Does not match the signed original: the server would refuse this signature."}</p>
          <button className="btn small" onClick={() => setText(ORIGINAL)} disabled={same}>Restore original</button>
        </>
      )}
    </div>
  );
}

const FALLBACK: Record<string, number> = { aog_cost_per_hour: 15000, unplanned_aog_hours: 96, p_aog_advisory: 0.15, p_aog_caution: 0.4, p_aog_warning: 0.75, labour_rate: 95, parts_cost_per_ticket: 4200, flight_hours_per_day: 8 };

/** The business case for one ticket, using the same formulas as the KPI ledger. */
export function ValueLab({ params }: { params: CostParam[] | null }) {
  const p = { ...FALLBACK, ...Object.fromEntries((params ?? []).map((x) => [x.name, x.value])) };
  const [severity, setSeverity] = useState<Severity>("WARNING");
  const [hours, setHours] = useState(16);
  const [techs, setTechs] = useState(1);
  const [aog, setAog] = useState<number | null>(null);
  const cost = aog ?? p.aog_cost_per_hour;
  const v = ticketValue({
    probability: p[`p_aog_${severity.toLowerCase()}`], unplannedHours: p.unplanned_aog_hours, plannedHours: hours, technicians: techs,
    aogCostPerHour: cost, labourRate: p.labour_rate, partsCost: p.parts_cost_per_ticket, flightHoursPerDay: p.flight_hours_per_day,
  });
  const scale = Math.max(v.gross, v.plannedCost, 1);
  return (
    <div>
      <p className="muted">An estimate of what acting early could be worth. These are assumptions, not measurements. Changes here are not saved; edit the shared assumptions on the Audit and KPIs page.</p>
      <div className="grid cols-2">
        <div className="slider"><label htmlFor="v-sev">Severity of the finding</label>
          <select id="v-sev" value={severity} onChange={(e) => setSeverity(e.target.value as Severity)}><option>ADVISORY</option><option>CAUTION</option><option>WARNING</option></select></div>
        <div className="slider"><label htmlFor="v-aog">Cost of one grounded hour: <span className="mono">{fmtUsd(cost)}</span></label>
          <input id="v-aog" type="range" min={1000} max={60000} step={1000} value={cost} onChange={(e) => setAog(Number(e.target.value))} /></div>
        <div className="slider"><label htmlFor="v-hours">Planned hangar hours: <span className="mono">{hours}</span></label>
          <input id="v-hours" type="range" min={2} max={72} step={2} value={hours} onChange={(e) => setHours(Number(e.target.value))} /></div>
        <div className="slider"><label htmlFor="v-tech">Technicians: <span className="mono">{techs}</span></label>
          <input id="v-tech" type="range" min={1} max={6} step={1} value={techs} onChange={(e) => setTechs(Number(e.target.value))} /></div>
      </div>
      <div className="bars" aria-live="polite">
        <span>Avoided grounding cost</span><div className="meter"><i style={{ transform: `scaleX(${v.gross / scale})` }} /></div><span className="mono">{fmtUsd(v.gross)}</span>
        <span>Planned maintenance cost</span><div className="meter quiet"><i style={{ transform: `scaleX(${v.plannedCost / scale})` }} /></div><span className="mono">{fmtUsd(v.plannedCost)}</span>
      </div>
      <p><span className="bigstat">{fmtUsd(v.saved)}</span> <span className="muted">estimated saving · {fmtNum(v.aogHoursAvoided, 1)} grounded hours avoided</span></p>
    </div>
  );
}

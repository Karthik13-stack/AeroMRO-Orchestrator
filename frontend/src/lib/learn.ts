/** Teaching models used by the Guide page. The constants mirror backend/app/hotpath/detector.py and
 * backend/app/services/kpi.py; the Guide labels its results as illustrations, never as operational values. */
import type { Severity } from "./types";

export const BASELINE_SAMPLES = 50;
export const EWMA_LAMBDA = 0.3;
export const CUSUM_K = 1.0;
export const CUSUM_LIMITS = { ADVISORY: 12, CAUTION: 24, WARNING: 48 } as const;

export function severityFor(cusum: number, ewma: number, z: number): Severity | null {
  if (cusum >= CUSUM_LIMITS.WARNING || Math.abs(z) >= 12) return "WARNING";
  if (cusum >= CUSUM_LIMITS.CAUTION || Math.abs(ewma) >= 5 || Math.abs(z) >= 8) return "CAUTION";
  if (cusum >= CUSUM_LIMITS.ADVISORY) return "ADVISORY";
  return null;
}

export interface LabPoint {
  flight: number;
  value: number; // reading / true baseline
  cusum: number;
  severity: Severity | null;
}

/** Small seeded generator so a run can be replayed exactly. */
function random(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const gaussian = (r: () => number) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());

/** One reading per flight: learn the baseline over the first samples, then score each new one. */
export function runDetector(flights: number, faultAt: number | null, driftPct: number, noisePct: number, seed = 7): LabPoint[] {
  const r = random(seed);
  const learn: number[] = [];
  const out: LabPoint[] = [];
  let mu = 0, sd = 1, ewma = 0, up = 0, down = 0;
  for (let flight = 0; flight < flights; flight++) {
    const drift = faultAt !== null && flight >= faultAt ? (driftPct / 100) * (flight - faultAt + 1) : 0;
    const value = 1 + drift + (noisePct / 100) * gaussian(r);
    if (flight < BASELINE_SAMPLES) {
      learn.push(value);
      if (learn.length === BASELINE_SAMPLES) {
        mu = learn.reduce((a, b) => a + b, 0) / learn.length;
        sd = Math.max(Math.sqrt(learn.reduce((a, b) => a + (b - mu) ** 2, 0) / (learn.length - 1)), 1e-3 * mu);
      }
      out.push({ flight, value, cusum: 0, severity: null });
      continue;
    }
    const z = (value - mu) / sd;
    ewma = EWMA_LAMBDA * z + (1 - EWMA_LAMBDA) * ewma;
    up = Math.max(0, up + z - CUSUM_K);
    down = Math.max(0, down - z - CUSUM_K);
    const cusum = Math.max(up, down);
    out.push({ flight, value, cusum, severity: severityFor(cusum, ewma, z) });
  }
  return out;
}

export interface ValueInputs {
  probability: number;
  unplannedHours: number;
  plannedHours: number;
  technicians: number;
  aogCostPerHour: number;
  labourRate: number;
  partsCost: number;
  flightHoursPerDay: number;
}

/** The KPI formulas for one ticket (see KPI_FORMULAS.md). */
export function ticketValue(i: ValueInputs) {
  const aogHoursAvoided = i.probability * Math.max(0, i.unplannedHours - i.plannedHours);
  const gross = aogHoursAvoided * i.aogCostPerHour;
  const plannedCost = i.plannedHours * i.technicians * i.labourRate + i.partsCost;
  return { aogHoursAvoided, gross, plannedCost, saved: gross - plannedCost, flightHoursSaved: (aogHoursAvoided * i.flightHoursPerDay) / 24 };
}

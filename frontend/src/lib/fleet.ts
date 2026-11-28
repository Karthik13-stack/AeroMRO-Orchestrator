import { SEV_RANK } from "./format";
import type { AnomalyEvent, ProposalSummary, SeriesPoint, Severity } from "./types";

export type ChannelId = "strain_amp" | "hyd_press" | "gbox_vib";

export const CHANNELS: { id: ChannelId; suffix: string; short: string; title: string }[] = [
  { id: "strain_amp", suffix: "WING-SPAR-FIT-L", short: "Left wing spar strain", title: "Wing spar fitting: strain amplitude" },
  { id: "hyd_press", suffix: "HYD-PUMP-1", short: "Hydraulic pressure", title: "Hydraulic pump 1: pressure" },
  { id: "gbox_vib", suffix: "ENG1-GBOX", short: "Engine 1 gearbox vibration", title: "Engine 1 gearbox: vibration" },
];
export const SIGNAL_NAMES: Record<string, string> = { strain_amp: "strain amplitude", hyd_press: "hydraulic pressure", gbox_vib: "gearbox vibration" };

/** An event older than this many flights no longer colours a sensor (open drafts always do). */
export const RECENT_FLIGHTS = 100;

export function mergeSeries(seed: SeriesPoint[], live: SeriesPoint[] | undefined): SeriesPoint[] {
  if (!live?.length) return seed;
  const last = seed.length ? seed[seed.length - 1][0] : -1;
  return [...seed, ...live.filter((p) => p[0] > last)].slice(-400);
}

/** Percentage away from this aircraft's own baseline, from a (flight, reading / baseline) point. */
export const deviation = (p: SeriesPoint | undefined): number | null => (p ? (p[1] - 1) * 100 : null);
export const fmtDeviation = (d: number | null): string => {
  if (d === null) return "–";
  const size = Math.abs(d).toFixed(1);
  return size === "0.0" ? "0.0 %" : `${d > 0 ? "+" : "−"}${size} %`;
};

export function channelSeverity(aircraft: string, channel: ChannelId, events: AnomalyEvent[], open: ProposalSummary[], flight: number): Severity | null {
  const suffix = CHANNELS.find((c) => c.id === channel)!.suffix;
  const found: Severity[] = open.filter((p) => p.component_id === `${aircraft}-${suffix}`).map((p) => p.severity);
  for (const e of events) {
    // events stored by an earlier server run can carry flight numbers ahead of this one: ignore them
    if (e.aircraft_id === aircraft && e.channel === channel && e.flight_index <= flight && flight - e.flight_index <= RECENT_FLIGHTS) found.push(e.severity);
  }
  return found.reduce<Severity | null>((worst, s) => (worst === null || SEV_RANK[s] > SEV_RANK[worst] ? s : worst), null);
}

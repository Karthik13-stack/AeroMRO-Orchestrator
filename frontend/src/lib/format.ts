import type { AnomalyEvent, AuditStep, Severity } from "./types";

export const SEV_RANK: Record<Severity, number> = { ADVISORY: 1, CAUTION: 2, WARNING: 3 };

export const fmtInt = (n: number): string => Math.round(n).toLocaleString("en-US");
export const fmtUsd = (n: number): string => `$${Math.round(n).toLocaleString("en-US")}`;
export const fmtNum = (n: number, d = 1): string => n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });

/** Hash as 8 groups of 8 hex characters. */
export const groupHash = (h: string): string[] => (h.match(/.{1,8}/g) ?? []);

export function ageLabel(iso: string, now: number = Date.now()): string {
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return `${Math.floor(s / 86400)}d`;
}

/** Decimal places so that the span of the data is readable (0.999 / 1.000 / 1.001 on quiet channels). */
export function tickDecimals(values: number[]): number {
  if (!values.length) return 2;
  const span = Math.max(...values) - Math.min(...values);
  if (!isFinite(span) || span <= 0) return 3;
  return Math.min(6, Math.max(1, Math.ceil(-Math.log10(span / 4))));
}

export interface AnomalyGroup {
  key: string;
  aircraft_id: string;
  channel: string;
  severity: Severity;
  since_flight: number;
  latest_flight: number;
  peak_score: number;
  count: number;
}

/** One row per aircraft + signal + severity: "since flight X, latest Y, peak score Z". */
export function groupAnomalies(events: AnomalyEvent[]): AnomalyGroup[] {
  const map = new Map<string, AnomalyGroup>();
  for (const e of events) {
    const key = `${e.aircraft_id}|${e.channel}|${e.severity}`;
    const g = map.get(key);
    if (!g) {
      map.set(key, { key, aircraft_id: e.aircraft_id, channel: e.channel, severity: e.severity, since_flight: e.flight_index,
        latest_flight: e.flight_index, peak_score: e.score, count: 1 });
    } else {
      g.since_flight = Math.min(g.since_flight, e.flight_index);
      g.latest_flight = Math.max(g.latest_flight, e.flight_index);
      g.peak_score = Math.max(g.peak_score, e.score);
      g.count += 1;
    }
  }
  return [...map.values()].sort((a, b) => SEV_RANK[b.severity] - SEV_RANK[a.severity] || b.latest_flight - a.latest_flight);
}

export interface StepStage {
  agent: string;
  steps: AuditStep[];
  headline: string;
  alerts: AuditStep[];
  routine: AuditStep[];
}

const ALERT_KINDS = new Set(["validation_retry", "escalated", "gate_refused", "suppressed", "superseded", "ticket_refused",
  "holds_released_on_failure", "duplicate_event"]);
/** [singular, plural] */
const KIND_WORDS: Record<string, [string, string]> = { rag_verify: ["document check", "document checks"], rag_retrieve: ["search", "searches"],
  rag_cite: ["citation", "citations"], tool_call: ["ERP tool call", "ERP tool calls"], rul_estimate: ["RUL estimate", "RUL estimates"],
  policy_rul: ["policy RUL", "policy RULs"], validation_ok: ["validation", "validations"] };

export const isAlertStep = (s: AuditStep): boolean => ALERT_KINDS.has(s.kind) || (s.kind === "rag_verify" && s.data["result"] === "superseded");

/** Group the flat timeline by agent with a one-line headline per stage. */
export function groupSteps(steps: AuditStep[]): StepStage[] {
  const order: string[] = [];
  const by = new Map<string, AuditStep[]>();
  for (const s of steps) {
    if (!by.has(s.agent)) {
      by.set(s.agent, []);
      order.push(s.agent);
    }
    by.get(s.agent)!.push(s);
  }
  return order.map((agent) => {
    const list = by.get(agent)!;
    const counts = new Map<string, number>();
    for (const s of list) counts.set(s.kind, (counts.get(s.kind) ?? 0) + 1);
    const parts = [...counts.entries()].filter(([k]) => KIND_WORDS[k]).map(([k, n]) => `${n} ${KIND_WORDS[k][n === 1 ? 0 : 1]}`);
    const headline = `${list.length} step${list.length === 1 ? "" : "s"}${parts.length ? `: ${parts.join(", ")}` : ""}`;
    const alerts = list.filter(isAlertStep);
    return { agent, steps: list, headline, alerts, routine: list.filter((s) => !isAlertStep(s)) };
  });
}

/** Human sentence for a step (never raw JSON). */
export function describeStep(s: AuditStep): string {
  const d = s.data as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  switch (s.kind) {
    case "anomaly_received": return `Received ${d.severity} event ${d.event_id}`;
    case "rul_estimate": return `Remaining life: median ${fmtInt(d.p50)} cycles, conservative ${fmtInt(d.p05)}${d.ood ? " (outside validated range, fallback used)" : ""}`;
    case "policy_rul": return `No physics model for this component: fixed ${fmtInt(d.cycles)}-cycle inspection policy`;
    case "rag_plan": return `Planned ${d.all_queries?.length ?? 0} searches`;
    case "rag_retrieve": return `Searched "${d.query}": ${d.hits?.length ?? 0} passages`;
    case "rag_verify":
      return d.result === "applicable" ? `${d.doc}: applicable. ${d.details}`
        : d.result === "superseded" ? `${d.doc}: superseded, followed to ${d.followed_to}`
        : `${d.doc}: ${String(d.result).replace("_", " ")}${d.details ? `. ${d.details}` : d.reason ? `. ${d.reason}` : ""}`;
    case "rag_cite": return `Cited ${(d.citations ?? []).join(", ")} for ${d.task}`;
    case "tool_call": return `ERP ${d.tool}${d.ok === false ? " (nothing available)" : d.ok === true ? " (hold placed)" : ""}${d.part ? ` ${d.part}` : d.tool_id ? ` ${d.tool_id}` : ""}`;
    case "validation_retry": return `Output failed validation (attempt ${d.attempt}), retrying: ${d.error}`;
    case "validation_ok": return `Output validated (${d.task})`;
    case "escalated": return `Escalated to a human: ${d.reason ?? d.error ?? ""}`;
    case "proposal_compiled": return `Compiled draft proposal (revision ${d.revision})`;
    case "gate_refused": return `Sign-off refused: ${d.code}`;
    case "decision_accepted": return `Decision ${d.decision} accepted from ${d.engineer}`;
    case "ticket_issued": return `Work ticket ${d.ticket_id} issued`;
    case "ticket_created": return `Ticket service created ${d.ticket_id}`;
    case "rejected": return `Rejected; ${d.released_holds} hold(s) released`;
    case "superseded": return `Earlier proposal ${d.old} superseded by a higher-severity event`;
    case "suppressed": return `Suppressed: ${d.reason}`;
    default: return s.kind.replace(/_/g, " ");
  }
}

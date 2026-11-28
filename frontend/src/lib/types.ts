export type Severity = "ADVISORY" | "CAUTION" | "WARNING";
export type Decision = "APPROVE" | "REJECT" | "REQUEST_CHANGES";
export type ProposalStatus = "PENDING_REVIEW" | "TICKETED" | "REJECTED" | "SUPERSEDED" | "ESCALATED";
export type PanelId = "anomaly" | "twin" | "citations" | "logistics" | "reasoning";

export interface Health {
  status: "ok" | "degraded";
  version: string;
  audit: { ok: boolean; checked: number; head_hash: string; broken_at: number | null; reason: string };
  sim: SimStatus;
  llm: string;
  twin_model: string;
  embedder: string;
  stream: string;
  disclaimer: string;
}
export interface SimStatus {
  flight: number;
  paused: boolean;
  loop_active: boolean;
  paused_reason: string | null;
  pending_warm_events: number;
  windows_processed: number;
  aircraft: string[];
}
export interface AircraftInfo {
  aircraft_id: string;
  msn: number;
  mods: string[];
  open_proposals: number;
  worst_severity: Severity | null;
  components: { component_id: string; type: string; label: string; part_number: string }[];
  faults: { kind: string; channel: string; onset_flight: number }[];
}
export type SeriesPoint = [number, number];
export interface ChannelSeries {
  own: SeriesPoint[];
  others: Record<string, SeriesPoint[]>;
  unit: string;
  component_id: string;
}
export interface Telemetry {
  aircraft_id: string;
  flight: number;
  series: Record<string, ChannelSeries>;
}
export interface AnomalyEvent {
  event_id: string;
  aircraft_id: string;
  component_id: string;
  channel: string;
  phase: string;
  flight_index: number;
  window_index: number;
  severity: Severity;
  score: number;
  z: number;
  ewma: number;
  observed_mean: number;
  baseline_mean: number;
  detected_at: string;
}
export interface ProposalSummary {
  proposal_id: string;
  component_id: string;
  component_label: string;
  aircraft_id: string;
  severity: Severity;
  status: ProposalStatus;
  revision: number;
  created_at: string;
  updated_at: string;
  p05_cycles: number;
  p50_cycles: number;
  ood_flag: boolean;
  payload_hash: string;
  open_issues: number;
}
export interface Citation {
  doc_id: string;
  revision: string;
  chunk_id: string;
  title: string;
  text: string;
}
export interface Applicability {
  msn_ok: boolean;
  part_number_ok: boolean;
  mod_status_ok: boolean;
  passed: boolean;
  details: string;
}
export interface Task {
  task_id: string;
  doc_id: string;
  kind: "AD" | "MPD" | "AMM";
  title: string;
  description: string;
  interval_cycles: number | null;
  citations: Citation[];
  applicability: Applicability;
}
export interface RUL {
  p50_cycles: number;
  p05_cycles: number;
  damage_index: number;
  model_version: string;
  ood_flag: boolean;
  conservative_recommendation: string | null;
  ood_reasons: string[];
  cycles_now: number;
  crack_mm_now: number | null;
}
export interface Curve {
  cycles: number[];
  damage_p50: number[];
  damage_lo: number[];
  damage_hi: number[];
  threshold: number;
  current_cycle: number;
  reconstructed_until: number;
  fallback: boolean;
}
export interface AuditStep {
  seq: number;
  ts: string;
  agent: string;
  kind: string;
  data: Record<string, unknown>;
  step_hash: string;
  prev_hash?: string;
  run_id?: string;
}
export interface Evidence {
  anomaly: AnomalyEvent;
  twin: { rul: RUL; curve: Curve | null };
  citations: { tasks: Task[]; set_aside: { doc_id: string; revision: string; reason: string }[]; queries: string[] };
  logistics: {
    parts: { part_number: string; description: string; qty: number; location: string; hold_id: string | null; contingent: boolean }[];
    tools: { tool_id: string; name: string; start: string; end: string }[];
    technicians: { tech_id: string; name: string; certifications: string[]; start: string; end: string; hours: number }[];
    slot: { bay: string; start: string; end: string } | null;
    safety: string[];
    open_issues: string[];
    rationale: string;
    duration_h: number;
    hold_ttl_s: number;
  };
  reasoning: { steps: AuditStep[]; head_hash: string };
}
export interface Proposal {
  proposal_id: string;
  severity: Severity;
  revision: number;
  open_issues: string[];
  evidence_digest: string;
  rul: RUL;
  component_id: string;
  aircraft_id: string;
  status: "DRAFT";
}
export interface ProposalDetail {
  proposal_id: string;
  status: ProposalStatus;
  revision: number;
  proposal: Proposal;
  payload_hash: string;
  evidence: Evidence;
  viewed_panels: PanelId[];
  evidence_ok: boolean;
  panels: PanelId[];
  reviews: { engineer_id: string; decision: Decision; created_at: string; notes: string }[];
  ticket: { ticket_id: string; created_at: string; engineer_id: string } | null;
  signing_messages: Record<Decision, string>;
  component_label: string;
}
export interface Engineer {
  engineer_id: string;
  name: string;
  role: string;
  license_expires: string;
  has_key: boolean;
  key_fingerprint: string;
  public_key: string;
}
export interface Kpis {
  tickets: number;
  aog_events_avoided: number;
  aog_hours_avoided: number;
  gross_aog_cost_avoided: number;
  planned_cost: number;
  cost_saved: number;
  flight_hours_saved: number;
  cost_saved_per_flight_hour_saved: number;
}
export interface CostParam {
  name: string;
  value: number;
  unit: string;
  description: string;
  default: number;
}
export interface AuditPage {
  steps: AuditStep[];
  total: number;
  head_hash: string;
}
export interface Verify {
  ok: boolean;
  checked: number;
  head_hash: string;
  broken_at: number | null;
  reason: string;
}
export interface RefusalBody {
  code: string;
  message: string;
}
export interface SimStage {
  stage: "anomaly" | "twin" | "tasks" | "draft" | "verifier";
  summary: string;
  data: Record<string, unknown>;
}
export interface SimRun {
  run_id: string;
  simulation: true;
  status: "RUNNING" | "DRAFT" | "FAILED";
  stages: SimStage[];
  error: string | null;
}

import type {
  AircraftInfo, AnomalyEvent, AuditPage, CostParam, Engineer, Health, Kpis, PanelId, ProposalDetail, ProposalSummary,
  RefusalBody, SimRun, SimStatus, Telemetry, Verify,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, public body: unknown, message: string) {
    super(message);
  }
  get refusal(): RefusalBody | null {
    const b = this.body as Partial<RefusalBody> | null;
    return b && typeof b.code === "string" ? { code: b.code, message: String(b.message ?? "") } : null;
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const d = data as { detail?: unknown } | null;
    const msg = typeof d?.detail === "string" ? d.detail : `${method} ${path} failed (${res.status})`;
    throw new ApiError(res.status, data, msg);
  }
  return data as T;
}

export const api = {
  health: () => call<Health>("GET", "/api/health"),
  aircraft: () => call<AircraftInfo[]>("GET", "/api/aircraft"),
  telemetry: (id: string) => call<Telemetry>("GET", `/api/aircraft/${id}/telemetry`),
  anomalies: (limit = 300) => call<AnomalyEvent[]>("GET", `/api/anomalies?limit=${limit}`),
  proposals: () => call<ProposalSummary[]>("GET", "/api/proposals"),
  proposal: (id: string, engineerId?: string) =>
    call<ProposalDetail>("GET", `/api/proposals/${encodeURIComponent(id)}${engineerId ? `?engineer_id=${engineerId}` : ""}`),
  recordView: (id: string, engineer_id: string, panel: PanelId) =>
    call<{ viewed_panels: PanelId[]; evidence_ok: boolean }>("POST", `/api/proposals/${encodeURIComponent(id)}/evidence-views`, { engineer_id, panel }),
  review: (id: string, payload: unknown) => call<{ status: string; ticket: unknown }>("POST", `/api/proposals/${encodeURIComponent(id)}/review`, payload),
  engineers: () => call<Engineer[]>("GET", "/api/engineers"),
  enrollKey: (id: string, public_key: string) => call<{ key_fingerprint: string }>("PUT", `/api/engineers/${id}/key`, { public_key }),
  audit: (limit: number, offset: number) => call<AuditPage>("GET", `/api/audit?limit=${limit}&offset=${offset}`),
  verify: () => call<Verify>("GET", "/api/audit/verify"),
  kpis: () => call<Kpis>("GET", "/api/kpis"),
  costParams: () => call<CostParam[]>("GET", "/api/cost-params"),
  putCostParams: (p: Record<string, number>) => call<CostParam[]>("PUT", "/api/cost-params", p),
  injectFault: (aircraft_id: string, kind: string) => call<unknown>("POST", "/api/faults", { aircraft_id, kind }),
  faults: () => call<{ aircraft_id: string; kind: string }[]>("GET", "/api/faults"),
  tickets: () => call<unknown[]>("GET", "/api/tickets"),
  simStart: () => call<{ run_id: string; simulation: true }>("POST", "/api/sim/inject-fault"),
  simRun: (id: string) => call<SimRun>("GET", `/api/sim/${encodeURIComponent(id)}`),
  sim: () => call<SimStatus>("GET", "/api/sim"),
  simStep: (n: number) => call<SimStatus>("POST", `/api/sim/step?n=${n}`),
  simPause: () => call<SimStatus>("POST", "/api/sim/pause"),
  simResume: () => call<SimStatus>("POST", "/api/sim/resume"),
};

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { ageLabel, fmtInt } from "../lib/format";
import type { ProposalSummary } from "../lib/types";
import { useAsync } from "../hooks/useAsync";
import type { LiveState } from "../hooks/useLive";
import { ErrorNote, Loading, SeverityBadge } from "../components/marks";

type Tab = "awaiting" | "ticketed" | "closed";
const TABS: { id: Tab; label: string; test: (p: ProposalSummary) => boolean }[] = [
  { id: "awaiting", label: "Awaiting signature", test: (p) => p.status === "PENDING_REVIEW" },
  { id: "ticketed", label: "Ticket issued", test: (p) => p.status === "TICKETED" },
  { id: "closed", label: "Closed", test: (p) => !["PENDING_REVIEW", "TICKETED"].includes(p.status) },
];
const STATUS_TEXT: Record<string, string> = { PENDING_REVIEW: "Awaiting signature", TICKETED: "Ticket issued", REJECTED: "Rejected", SUPERSEDED: "Superseded", ESCALATED: "Escalated to a human" };

export function Strip({ p }: { p: ProposalSummary }) {
  return (
    <Link to={`/proposals/${encodeURIComponent(p.proposal_id)}`} className="strip" aria-label={`${p.component_label} ${p.aircraft_id}, ${p.severity}, ${STATUS_TEXT[p.status]}`}>
      <span className={`band ${p.severity}`} aria-hidden="true" />
      <div><strong>{p.component_label}</strong><div className="muted mono">{p.aircraft_id} · {p.proposal_id}</div></div>
      <div><SeverityBadge severity={p.severity} /></div>
      <div>
        <span className="muted">Conservative remaining life</span>
        <div className="mono"><span className="under">{fmtInt(p.p05_cycles)}</span> cycles{p.ood_flag ? " · fallback" : ""}</div>
      </div>
      <div style={{ textAlign: "right" }}>
        <div>{STATUS_TEXT[p.status]}</div>
        <span className="muted mono">rev {p.revision} · {ageLabel(p.created_at)}{p.open_issues ? ` · ${p.open_issues} open issue${p.open_issues > 1 ? "s" : ""}` : ""}</span>
      </div>
    </Link>
  );
}

export default function ProposalsPage({ live }: { live: LiveState }) {
  const { data, error, loading, reload } = useAsync(api.proposals, []);
  const [tab, setTab] = useState<Tab>("awaiting");
  useEffect(() => { reload(); /* eslint-disable-next-line */ }, [live.proposalTick, live.connected]);
  const rows = (data ?? []).filter(TABS.find((t) => t.id === tab)!.test);
  return (
    <div className="page">
        <h1>Proposals</h1>
        <p className="muted">Draft work packages from the agents. Nothing here is a work order: only a signed approval, verified by the ticket service, creates one.</p>
      <div className="tabs" role="tablist" aria-label="Proposal status">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} className="tab" onClick={() => setTab(t.id)}>
            {t.label} <span className="mono">{(data ?? []).filter(t.test).length}</span>
          </button>
        ))}
      </div>
      {loading && !data ? <Loading what="proposals" /> : error ? <ErrorNote error={error} /> : (
        <div className="grid" role="list">
          {rows.length === 0 && <p className="muted">Nothing here yet.{tab === "awaiting" ? " Inject a fault on the Fleet board to create a proposal." : ""}</p>}
          {rows.map((p) => <div role="listitem" key={p.proposal_id}><Strip p={p} /></div>)}
        </div>
      )}
      </div>
  );
}

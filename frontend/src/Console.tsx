import { useEffect } from "react";
import { NavLink, Outlet, Route, Routes } from "react-router-dom";
import { Disclaimer } from "./components/marks";
import { useAsync } from "./hooks/useAsync";
import type { LiveState } from "./hooks/useLive";
import { api } from "./lib/api";
import AuditPage from "./pages/AuditPage";
import FleetPage from "./pages/FleetPage";
import LearnPage from "./pages/LearnPage";
import ProposalsPage from "./pages/ProposalsPage";
import ReviewPage from "./pages/ReviewPage";

function ConsoleLayout({ live }: { live: LiveState }) {
  const health = useAsync(api.health, [live.proposalTick, live.anomalyTick, live.connected]);
  const proposals = useAsync(api.proposals, [live.proposalTick, live.connected]);
  const reload = health.reload;
  useEffect(() => {
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [reload]);

  // a failed refresh means the server is gone: never keep showing the last good status as current
  const h = health.error ? null : health.data;
  const waiting = (proposals.data ?? []).filter((p) => p.status === "PENDING_REVIEW").length;
  const flight = live.flight ?? h?.sim.flight;
  const feed = !live.connected ? { cls: "bad", text: "disconnected" }
    : h?.sim.paused ? { cls: "warn", text: `paused · flight ${flight ?? "–"}` }
    : { cls: "ok", text: `live · flight ${flight ?? "–"}` };

  return (
    <div className="console">
      <a className="skip-link" href="#main">Skip to content</a>
      <Disclaimer />
      <header className="topbar">
        <a href="/" className="brand" aria-label="AeroMRO Orchestrator, back to the story page">Aero<span>MRO</span></a>
        <nav className="nav" aria-label="Console">
          <NavLink to="/" end>Fleet</NavLink>
          <NavLink to="/proposals">Proposals{waiting > 0 && <span className="count" aria-label={`${waiting} awaiting signature`}>{waiting}</span>}</NavLink>
          <NavLink to="/audit">Audit and KPIs</NavLink>
          <NavLink to="/learn">Guide</NavLink>
        </nav>
        <div className="chips" aria-label="System status">
          <span className={`chip ${feed.cls}`} role="status"><i className="dot" aria-hidden="true" />{feed.text}</span>
          {h && <span className={`chip ${h.status === "ok" ? "ok" : "bad"}`} title={h.audit.reason || "audit chain verified"}>audit {h.status === "ok" ? "verified" : "DEGRADED"}</span>}
          {h && <span className="chip">LLM: {h.llm}</span>}
        </div>
      </header>
      {!live.connected && <div className="offline" role="alert">No live connection to the server. Values shown are the last received and are not updating. Reconnecting…</div>}
      <main id="main"><Outlet /></main>
    </div>
  );
}

/** The operational console (calm, high-contrast, no parallax). */
export default function Console({ live }: { live: LiveState }) {
  return (
    <Routes>
      <Route element={<ConsoleLayout live={live} />}>
        <Route index element={<FleetPage live={live} />} />
        <Route path="proposals" element={<ProposalsPage live={live} />} />
        <Route path="proposals/:id" element={<ReviewPage proposalTick={live.proposalTick} />} />
        <Route path="audit" element={<AuditPage live={live} />} />
        <Route path="learn" element={<LearnPage live={live} />} />
      </Route>
    </Routes>
  );
}

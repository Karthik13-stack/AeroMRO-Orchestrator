import type { ReactNode } from "react";
import type { Severity } from "../lib/types";

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span className={`sev ${severity}`}>
      <i aria-hidden="true" />
      {severity}
    </span>
  );
}

export function Disclaimer() {
  return (
    <div className="banner" role="note">
      Synthetic data. Decision-support only. Not flight-certified. All manuals, regulations and parts are invented for this demo.
    </div>
  );
}

export function Callout({ kind = "warn", title, children }: { kind?: "warn" | "bad" | "ok"; title?: string; children: ReactNode }) {
  return (
    <div className={`callout ${kind === "warn" ? "" : kind}`} role={kind === "bad" ? "alert" : "status"}>
      {title && <strong>{title}</strong>}
      {children}
    </div>
  );
}

export function Loading({ what = "data" }: { what?: string }) {
  return <p className="muted" role="status">Loading {what}...</p>;
}

export function ErrorNote({ error }: { error: string }) {
  return <Callout kind="bad" title="Could not load: ">{error}. Is the server running?</Callout>;
}

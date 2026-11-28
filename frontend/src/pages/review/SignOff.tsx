import { useState } from "react";
import { api, ApiError } from "../../lib/api";
import { signDecision } from "../../lib/crypto";
import { panelLabel, PANELS } from "../../lib/panels";
import type { Decision, Engineer, PanelId, ProposalDetail, RefusalBody } from "../../lib/types";
import { Callout } from "../../components/marks";
import { useSigningKey } from "./useSigningKey";

export const GUIDANCE: Record<string, string> = {
  EVIDENCE_NOT_VIEWED: "Open every evidence tab and keep each one open for a moment until its stamp fills, then try again.",
  HASH_MISMATCH: "The proposal changed after you loaded it (for example after a change request). Reload the page, review the new revision and sign again.",
  BAD_SIGNATURE: "The signature does not match the key registered for this engineer. Create and enroll a new key in this browser, then sign again.",
  KEY_INVALID: "No valid signing key is registered for this engineer. Create and enroll a key below.",
  LICENSE_EXPIRED: "This engineer's licence has expired, so the server refuses the signature. Choose a licensed engineer.",
  ROLE_NOT_PERMITTED: "This person's role cannot sign decisions. Only certifying engineers can.",
  UNKNOWN_ENGINEER: "The server does not know this engineer.",
  HOLDS_LOST: "The tentative holds lapsed and a resource is no longer free. Choose 'Request changes' so logistics can re-plan, then sign the new revision.",
  MALFORMED_DECISION: "The decision could not be read. Reload the page and try again.",
};

interface Props {
  detail: ProposalDetail;
  engineers: Engineer[];
  engineerId: string;
  onEngineer: (id: string) => void;
  viewed: PanelId[];
  digestOk: boolean | null;
  onChanged: () => void;
}

export default function SignOff({ detail, engineers, engineerId, onEngineer, viewed, digestOk, onChanged }: Props) {
  const eng = engineers.find((e) => e.engineer_id === engineerId);
  const key = useSigningKey(eng, onChanged);
  const [decision, setDecision] = useState<Decision>("APPROVE");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<RefusalBody | null>(null);
  const [result, setResult] = useState<string | null>(null);

  const open = detail.status === "PENDING_REVIEW";
  const missing = PANELS.filter((p) => !viewed.includes(p.id));
  const today = new Date().toISOString().slice(0, 10);
  const licenceExpired = !!eng && eng.license_expires < today;
  const roleBad = !!eng && eng.role !== "CERTIFYING_ENGINEER";

  const needs: string[] = [];
  if (missing.length) needs.push(`open the ${missing.map((m) => `"${m.label}"`).join(", ")} tab${missing.length > 1 ? "s" : ""} until the stamp fills`);
  if (digestOk === false) needs.push("the evidence on screen does not match the hashed digest: reload before signing");
  if (!key.stored && !key.problem) needs.push("create and enroll a demo signing key");
  if (key.mismatch) needs.push("re-enroll the key (the one in this browser differs from the registered one)");
  if (key.unregistered) needs.push("enroll the key (this browser has a key, but none is registered for this engineer on the server)");
  if (decision === "REQUEST_CHANGES" && !notes.trim()) needs.push("write a note describing the change you need");
  const canSign = open && needs.length === 0 && !key.problem && !busy && digestOk === true;

  const sign = async () => {
    if (!key.stored) return;
    setBusy(true);
    setRefusal(null);
    setResult(null);
    try {
      // sign the LOCALLY computed message "AEROMRO-v1|DECISION|hash" (never a server-supplied string)
      const signature = await signDecision(key.stored.privateKey, decision, detail.payload_hash);
      const r = await api.review(detail.proposal_id, { proposal_id: detail.proposal_id, engineer_id: engineerId, decision,
        payload_hash: detail.payload_hash, signature, notes });
      setResult(r.status === "TICKETED" ? "Approved and signed. The ticket service verified the signature and created the work ticket." : `Decision recorded: ${r.status}.`);
      onChanged();
    } catch (e) {
      if (e instanceof ApiError && e.refusal) setRefusal(e.refusal);
      else setRefusal({ code: "ERROR", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="hud hud-pad" aria-labelledby="signoff-h" id="sign-off">
      <h2 id="signoff-h">Sign-off</h2>
      {!open && <Callout kind="ok">This proposal is {detail.status.toLowerCase().replace("_", " ")}. No further decision is possible.</Callout>}
      <div className="grid cols-2">
        <div>
          <label htmlFor="engineer">Engineer</label>
          <select id="engineer" value={engineerId} onChange={(e) => onEngineer(e.target.value)} disabled={!open}>
            {engineers.map((e) => <option key={e.engineer_id} value={e.engineer_id}>{e.name} ({e.engineer_id})</option>)}
          </select>
          {eng && <p className="muted" style={{ marginTop: 6 }}>{eng.role.replace("_", " ").toLowerCase()} · licence valid to <span className="mono">{eng.license_expires}</span></p>}
          {licenceExpired && <Callout kind="bad">Licence expired. You may attempt to sign to see the refusal, but the server will not accept it.</Callout>}
          {roleBad && <Callout kind="bad">This role cannot sign decisions.</Callout>}
        </div>
        <div>
          <fieldset style={{ border: 0, padding: 0, margin: 0 }} disabled={!open}>
            <legend className="muted" style={{ fontSize: 13 }}>Decision</legend>
            {(["APPROVE", "REJECT", "REQUEST_CHANGES"] as Decision[]).map((d) => (
              <label key={d} style={{ display: "flex", gap: 8, alignItems: "center", color: "var(--text)", minHeight: 36 }}>
                <input type="radio" name="decision" value={d} checked={decision === d} onChange={() => setDecision(d)} style={{ minHeight: 0 }} />
                {d === "APPROVE" ? "Approve (creates the work ticket)" : d === "REJECT" ? "Reject (releases all holds)" : "Request changes"}
              </label>
            ))}
          </fieldset>
        </div>
      </div>

      <label htmlFor="notes" style={{ marginTop: 12 }}>Notes {decision === "REQUEST_CHANGES" ? "(required)" : "(optional)"}</label>
      <textarea id="notes" value={notes} onChange={(e) => setNotes(e.target.value)} disabled={!open} />

      <div className="callout" style={{ marginTop: 12 }}>
        <strong>Demo key (stand-in for a hardware token, WebAuthn or HSM).</strong>{" "}
        {key.problem ? <span>{key.problem}</span> : key.stored ? (
          <span>Key stored in this browser (non-extractable), fingerprint <span className="mono">{key.localFingerprint}</span>.{key.mismatch && <strong> Registered fingerprint is {key.serverFingerprint}: they differ.</strong>}{key.unregistered && <strong> The server has no key registered for this engineer.</strong>}</span>
        ) : <span>No key in this browser for {engineerId}.</span>}
        {!key.problem && (!key.stored || key.mismatch || key.unregistered) && <div style={{ marginTop: 8 }}><button className="btn small" onClick={key.create} disabled={key.busy || !open}>{key.busy ? "Creating..." : "Create and enroll key"}</button></div>}
        {key.error && <div role="alert">{key.error}</div>}
      </div>

      {!canSign && open && <p className="muted" id="need-line">Still needed: {needs.length ? needs.join("; ") : "checking evidence"}.</p>}
      <div className="row">
        <button className="btn primary" disabled={!canSign} onClick={sign} aria-describedby="need-line">
          {busy ? "Signing..." : `Sign and ${decision === "APPROVE" ? "approve" : decision === "REJECT" ? "reject" : "request changes"}`}
        </button>
      </div>
      {refusal && (
        <div role="alert" className="callout bad" style={{ marginTop: 12 }}>
          <strong>{refusal.code}</strong>: {refusal.message}
          {GUIDANCE[refusal.code] && <p style={{ margin: "6px 0 0" }}>{GUIDANCE[refusal.code]}</p>}
        </div>
      )}
      {result && <Callout kind="ok">{result}</Callout>}
    </section>
  );
}

export { panelLabel };

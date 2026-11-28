import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { evidenceDigest } from "../lib/canonical";
import { exportSpki, fingerprint, generateKeyPair, signingMessage } from "../lib/crypto";
import { keystore } from "../lib/keystore";
import { PANELS } from "../lib/panels";
import type { Evidence, ProposalDetail } from "../lib/types";

vi.mock("../components/Plot", () => ({ default: () => <div data-testid="plot" /> }));
import ReviewPage from "../pages/ReviewPage";

const HASH = "c".repeat(64);
const evidence: Evidence = {
  anomaly: { event_id: "EV", aircraft_id: "AC-002", component_id: "AC-002-WING-SPAR-FIT-L", channel: "strain_amp", phase: "CRUISE", flight_index: 70, window_index: 352,
    severity: "CAUTION", score: 30, z: 6, ewma: 5, observed_mean: 270, baseline_mean: 250, detected_at: "2026-01-01T00:00:00Z" },
  twin: { rul: { p50_cycles: 9000, p05_cycles: 6000, damage_index: 0.4, model_version: "m1", ood_flag: false, conservative_recommendation: null, ood_reasons: [], cycles_now: 0, crack_mm_now: 5 }, curve: null },
  citations: { tasks: [], set_aside: [], queries: [] },
  logistics: { parts: [], tools: [], technicians: [], slot: null, safety: [], open_issues: [], rationale: "r", duration_h: 8, hold_ttl_s: 14400 },
  reasoning: { steps: [], head_hash: "0".repeat(64) },
};

interface World { viewed: string[]; status: string; digest: string; reviewBody: Record<string, unknown> | null; reviewReply: { status: number; body: unknown }; enrolled: string; calls: string[] }
let w: World;

async function detail(): Promise<ProposalDetail> {
  return {
    proposal_id: "WP-1", status: w.status as ProposalDetail["status"], revision: 1, payload_hash: HASH, evidence, viewed_panels: w.viewed as ProposalDetail["viewed_panels"],
    evidence_ok: w.viewed.length === 5, panels: PANELS.map((p) => p.id), reviews: [], ticket: w.status === "TICKETED" ? { ticket_id: "WT-1", created_at: "", engineer_id: "ENG-001" } : null,
    signing_messages: { APPROVE: signingMessage("APPROVE", HASH), REJECT: signingMessage("REJECT", HASH), REQUEST_CHANGES: signingMessage("REQUEST_CHANGES", HASH) },
    component_label: "Left wing spar fitting",
    proposal: { proposal_id: "WP-1", severity: "CAUTION", revision: 1, open_issues: ["Contingency spare SPAR-FIT-7001 is not available in stock."], evidence_digest: w.digest,
      rul: evidence.twin.rul, component_id: "AC-002-WING-SPAR-FIT-L", aircraft_id: "AC-002", status: "DRAFT" },
  };
}

beforeEach(async () => {
  w = { viewed: [], status: "PENDING_REVIEW", digest: await evidenceDigest(evidence), reviewBody: null, reviewReply: { status: 200, body: { status: "TICKETED", ticket: {} } }, enrolled: "", calls: [] };
  localStorage.clear();
  await keystore.delete("ENG-001");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const m = init?.method ?? "GET";
    const json = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s });
    w.calls.push(`${m} ${url}`);
    if (url.startsWith("/api/engineers") && m === "GET") {
      const fp = w.enrolled ? await fingerprint(w.enrolled) : "";
      return json([{ engineer_id: "ENG-001", name: "Dana Whitfield", role: "CERTIFYING_ENGINEER", license_expires: "2099-01-01", has_key: !!w.enrolled, key_fingerprint: fp, public_key: w.enrolled },
        { engineer_id: "ENG-002", name: "Rohan Mehta", role: "CERTIFYING_ENGINEER", license_expires: "2025-01-31", has_key: false, key_fingerprint: "", public_key: "" }]);
    }
    if (url.includes("/key") && m === "PUT") { w.enrolled = JSON.parse(String(init!.body)).public_key; return json({ key_fingerprint: "x" }); }
    if (url.includes("/evidence-views")) { const p = JSON.parse(String(init!.body)).panel; if (!w.viewed.includes(p)) w.viewed.push(p); return json({ viewed_panels: w.viewed, evidence_ok: w.viewed.length === 5 }); }
    if (url.endsWith("/review")) { w.reviewBody = JSON.parse(String(init!.body)); return json(w.reviewReply.body, w.reviewReply.status); }
    if (url.startsWith("/api/proposals/WP-1")) return json(await detail());
    return json({}, 404);
  }));
});

function mount(dwellMs = 25) {
  return render(<MemoryRouter initialEntries={["/console/proposals/WP-1"]}><Routes><Route path="/console/proposals/:id" element={<ReviewPage dwellMs={dwellMs} />} /></Routes></MemoryRouter>);
}
const tab = (label: string) => screen.getByRole("tab", { name: new RegExp(label, "i") });
const signBtn = () => screen.getByRole("button", { name: /^Sign and/i });
async function openAll(user: ReturnType<typeof userEvent.setup>) {
  for (const p of PANELS) { await user.click(tab(p.label)); await waitFor(() => expect(within(tab(p.label)).getByRole("img", { name: "inspected" })).toBeInTheDocument()); }
}
async function enroll(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: /create and enroll key/i }));
  await screen.findByText(/Key stored in this browser/i);
}

describe("review screen", () => {
  it("shows the hash as 8 groups, the open-issues banner and the five evidence tabs", async () => {
    mount();
    const hash = await screen.findByLabelText(/Proposal hash c{64}/);
    expect(hash.querySelectorAll("span")).toHaveLength(8);
    expect(screen.getByText(/1 open issue/)).toBeInTheDocument();
    expect(screen.getAllByRole("tab")).toHaveLength(5);
  });

  it("keeps sign disabled and names exactly which tabs are still unstamped (same labels as the tabs)", async () => {
    mount();
    await screen.findByRole("button", { name: /^Sign and/i });
    expect(signBtn()).toBeDisabled();
    const need = screen.getByText(/Still needed:/);
    for (const p of PANELS) expect(need.textContent).toContain(`"${p.label}"`);
    expect(need.textContent).not.toMatch(/"Citations"/); // one label source for tabs and instructions
  });

  it("fills a tab's stamp only after it stays open for the dwell time, recorded server-side", async () => {
    const user = userEvent.setup();
    mount(30);
    await screen.findByRole("tablist", { name: "Evidence" });
    await waitFor(() => expect(within(tab("Anomaly")).getByRole("img", { name: "inspected" })).toBeInTheDocument());
    expect(w.calls.some((c) => c.startsWith("POST") && c.includes("evidence-views"))).toBe(true);
    expect(within(tab("Digital twin")).getByRole("img", { name: "not yet inspected" })).toBeInTheDocument();
    await user.click(tab("Digital twin"));
    await waitFor(() => expect(w.viewed).toContain("twin"));
  });

  it("does not stamp a tab that was left before the dwell time elapsed", async () => {
    const user = userEvent.setup();
    mount(150);
    await screen.findByRole("tablist", { name: "Evidence" });
    await user.click(tab("Logistics"));
    await user.click(tab("Reasoning path")); // leave Logistics immediately
    await new Promise((r) => setTimeout(r, 60));
    expect(w.viewed).not.toContain("logistics");
  });

  it("enables sign only after every tab is stamped AND a key is enrolled", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("tablist", { name: "Evidence" });
    await openAll(user);
    expect(signBtn()).toBeDisabled(); // all stamped, but no key yet
    expect(screen.getByText(/create and enroll a demo signing key/i)).toBeInTheDocument();
    await enroll(user);
    await waitFor(() => expect(signBtn()).toBeEnabled());
  });

  it("signs the locally built message and sends a decision the server can verify", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("tablist", { name: "Evidence" });
    await openAll(user);
    await enroll(user);
    await waitFor(() => expect(signBtn()).toBeEnabled());
    await user.click(signBtn());
    await screen.findByText(/Approved and signed/i);
    const body = w.reviewBody as { decision: string; payload_hash: string; signature: string; engineer_id: string };
    expect(body).toMatchObject({ decision: "APPROVE", payload_hash: HASH, engineer_id: "ENG-001" });
    const spki = Uint8Array.from(atob(w.enrolled), (c) => c.charCodeAt(0));
    const pub = await crypto.subtle.importKey("spki", spki, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
    const sig = Uint8Array.from(atob(body.signature), (c) => c.charCodeAt(0));
    expect(sig.length).toBe(64);
    expect(await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, pub, sig, new TextEncoder().encode(`AEROMRO-v1|APPROVE|${HASH}`))).toBe(true);
  });

  it("shows the refusal code with plain-language guidance", async () => {
    const user = userEvent.setup();
    w.reviewReply = { status: 422, body: { code: "LICENSE_EXPIRED", message: "licence expired on 2025-01-31" } };
    mount();
    await screen.findByRole("tablist", { name: "Evidence" });
    await openAll(user);
    await enroll(user);
    await waitFor(() => expect(signBtn()).toBeEnabled());
    await user.click(signBtn());
    const text = (await screen.findByText(/LICENSE_EXPIRED/)).closest("div")!.textContent;
    expect(text).toContain("licence expired on 2025-01-31"); // the server's message
    expect(text).toContain("licence has expired"); // plain-language guidance for this code
  });

  it("blocks signing when the evidence on screen does not match the digest inside the signed proposal", async () => {
    const user = userEvent.setup();
    w.digest = "f".repeat(64);
    mount();
    await screen.findByText(/Evidence integrity warning/i);
    await openAll(user);
    await enroll(user);
    expect(signBtn()).toBeDisabled();
    expect(screen.getByText(/does not match the hashed digest/i)).toBeInTheDocument();
  });

  it("requires a note before a change request can be signed", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("tablist", { name: "Evidence" });
    await openAll(user);
    await enroll(user);
    await user.click(screen.getByRole("radio", { name: /request changes/i }));
    expect(signBtn()).toBeDisabled();
    expect(screen.getByText(/write a note/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Notes/i), "Add a second technician");
    await waitFor(() => expect(signBtn()).toBeEnabled());
  });

  it("warns when the selected engineer's licence has expired but still lets the server refuse it", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByLabelText("Engineer");
    await user.selectOptions(screen.getByLabelText("Engineer"), "ENG-002");
    expect(await screen.findByText(/Licence expired/i)).toBeInTheDocument();
  });

  it("offers enrollment when this browser holds a key but the server has none registered", async () => {
    const pair = await generateKeyPair();
    await keystore.put({ engineer_id: "ENG-001", privateKey: pair.privateKey, publicKey: pair.publicKey, spki: await exportSpki(pair.publicKey), created: "t" });
    const user = userEvent.setup();
    mount();
    await screen.findByText(/The server has no key registered/i);
    await openAll(user);
    expect(signBtn()).toBeDisabled();
    expect(screen.getByText(/none is registered for this engineer on the server/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /create and enroll key/i }));
    await waitFor(() => expect(signBtn()).toBeEnabled());
  });

  it("is read-only once the proposal is closed", async () => {
    w.status = "TICKETED";
    mount();
    await screen.findByText(/Work ticket issued/i);
    expect(screen.getByText(/No further decision is possible/i)).toBeInTheDocument();
    expect(signBtn()).toBeDisabled();
    expect(screen.getByRole("radio", { name: /approve/i })).toBeDisabled();
  });
});

# Architecture

> All data, regulations, manuals and parts are **synthetic**. This is **not flight-certified** decision-support software; any real use needs review by a qualified compliance specialist.

## 1. Agent graph and the two paths

```mermaid
flowchart LR
  subgraph HOT["HOT PATH (deterministic, no LLM, never blocks)"]
    SIM[Telemetry simulator / stream] --> DET[Hampel + quality gate -> z, EWMA, CUSUM per aircraft/channel/phase]
  end
  DET -- "AnomalyEvent (bounded bus, publish_nowait)" --> WARM
  subgraph WARM["WARM PATH (async consumer -> LangGraph in a worker thread)"]
    ING[ingest: dedupe / suppress / supersede] --> TWIN[twin: Paris ROM + PINN ensemble -> RUL]
    TWIN --> RAG[compliance: plan, retrieve, verify, cite]
    RAG --> LOG[logistics: tentative ERP holds]
    LOG --> CMP[compile: evidence + canonical hash]
    CMP --> GATE{{gate: interrupt}}
    GATE --> DEC[process_decision: deterministic]
  end
  DEC -- APPROVE --> TKT[(TicketService: only ERP writer)]
  DEC -- REJECT --> REL[release holds]
  DEC -- REQUEST_CHANGES --> LOG
  DEC -- refused --> GATE
  UI[Browser: WebCrypto ECDSA signs the hash] -. signed decision .-> GATE
```

**Hot path.** `hotpath/` is a pure-Python/NumPy package that imports no LLM, graph, twin, RAG, ERP or service code (an AST test enforces it). The runtime processes each flight window by window in memory and publishes events with `publish_nowait` to a bounded bus (drop-oldest), so a slow or absent warm path cannot stall ingestion; a test patches the orchestrator to block forever and shows the hot path still processes every window.

**Warm path.** A separate asyncio consumer persists every anomaly event, publishes it on the WebSocket and, for events at or above `TRIGGER_MIN_SEVERITY`, runs the LangGraph in `asyncio.to_thread`. Graph state is JSON dicts, checkpointed by `SqliteSaver`; one thread per proposal (`thread_id = WP-<component>:<window>`). A pending proposal survives a process restart (tested).

## 2. The five agents

1. **Ingestion and anomaly detector.** Per aircraft/channel/flight phase: quality gate (reject a window with < 70 % good samples), vectorised NaN-aware Hampel filter (half-window 3, 3 sigma), a second-stage window-global MAD clip (5 sigma; catches spike clusters that defeat the local filter), then the first 50 good windows freeze the baseline (mean, std). After that: z-score, EWMA (lambda 0.3) and two-sided CUSUM. Severity: WARNING if CUSUM >= 48 or |z| >= 12; CAUTION if CUSUM >= 24, |EWMA| >= 5 or |z| >= 8; ADVISORY if CUSUM >= 12. An event is emitted on first crossing or escalation only, and the detector re-arms when the statistic falls back. **Measured deviation from the original design:** the CUSUM reference is **k = 1.0** (not 0.75) because the grid search on this simulator left only 0.7 of margin to the limit at 0.75 (max nominal CUSUM 11.3 vs limit 12) and 3.5 at 1.0 (8.5); worst-phase latency was unchanged. The synthetic simulator has four aircraft, three channels (strain amplitude, hydraulic pressure, gearbox vibration), five flight phases, 1 % spikes and 3 % bad samples, and injectable faults.
2. **Physics-informed digital twin.** Paris law `da/dN = C (dK)^m`, `dK = dSigma * Y(a) * sqrt(pi a)` (synthetic constants; critical crack 15 mm, plate half-width 40 mm). The reduced-order model (constant `Y0`, closed form) is optimistic; "truth" integrates the geometry-corrected ODE. A 4-64-64-64-1 tanh MLP learns `l(tau)` (`l = ln a`, `tau = N / T_rom`, which makes trajectories collapse); loss = data (weighted x5 near the critical size) + 0.3 physics residual + initial-condition loss. Five members trained on bootstrap resamples (about 90 s on one CPU thread) are fine-tuned per component, then sampled with **common random numbers** shared across members. Output: `RULEstimate` (p50, p05 from the pooled samples, damage index, model version, OOD flag) and a plot-ready fatigue curve. OOD triggers (stress or crack outside the training hull, member disagreement > 15 %, PINN median outside 0.6-1.4x the ROM, > 5 % of samples never crossing) switch to the conservative fallback: p05 = 25 % and p50 = 50 % of the ROM life with an "inspect within N cycles" recommendation. **Measured deviation:** the per-component fine-tune includes a self-distillation anchor to the pre-trained network (weight 10); physics-only fine-tuning drifted the crossing time by 27-43 %.
3. **Compliance and retrieval (agentic RAG).** Synthetic corpus: 16 documents / 22 chunks with revisions, effectivity (MSN ranges, part numbers, mods required/excluded) and supersession chains (the loader rejects dangling references and cycles; every chunk text starts with `SYNTHETIC`). Hybrid retrieval: own BM25 (identifier-preserving tokenizer), TF-IDF 1-2gram vectors (sentence-transformers if installed), reciprocal-rank fusion (k = 60) and a deterministic feature reranker. The agent plans queries (LLM) and **unions three always-on coverage queries** (so a poor plan can never hide a directive), retrieves, skips documents for other component types, follows supersession to the head revision, checks effectivity on the head, and builds every `Citation` from the real chunk (verbatim text, document, revision, chunk id). The LLM only proposes search queries.
4. **MRO operations and logistics.** An `ErpAdapter` interface with a mock SQLite ERP: `search_inventory`, `reserve_part` (soft hold with TTL), `reserve_tooling`, `check_hangar_slot`/`reserve_slot`, `roster_technicians` (certification, certificate validity, 12 h daily and 48 h weekly duty limits, no overlap) and `release_all`. Holds expire lazily, are exclusive, and are released on rejection or expiry. The agent drafts parts (including the contingent spare), tooling, technicians, the earliest slot at least 24 h out, and safety clearances; unmet needs become `open_issues` and are never hidden. All holds are tentative until a signed approval.
5. **Human-in-the-loop gatekeeper.** The compile step builds five evidence panels (anomaly, twin, citations, logistics, reasoning path) and an **evidence digest** (`sha256(canonical({...panels, reasoning_head}))`) stored *inside* the proposal, so the signed hash covers the evidence. The graph then stops at `interrupt()`. `process_decision` (deterministic code, not an agent) parses the decision, verifies the signature for **every** decision type (a REJECT has no ticket-service backstop), checks the **evidence-viewed record** (all five panels, same engineer, same payload hash), records the review, then routes. Any failure re-opens the gate with `CODE: detail` and changes nothing. The **stored** proposal is authoritative, never the resume payload.

## 3. Data flow, schemas and tables

`AnomalyEvent -> RULEstimate + FatigueCurve -> MandatoryTask[] (Citation, ApplicabilityCheck) -> PartLine/ToolLine/TechAssignment/HangarSlot -> WorkPackageProposal (status Literal["DRAFT"]) -> SignedDecision -> WorkTicket`. All agent outputs are Pydantic v2 models with `extra="forbid"`; `validate_with_retry` records `validation_retry` / `validation_ok` / `escalated` audit steps, retries up to 3 times, then raises `EscalationRequired` (the proposal is never built). Invalid data never travels downstream.

27 tables: the 22 required (`telemetry`, `anomaly_events`, `aircraft`, `components`, `twin_runs`, `reg_documents`, `doc_chunks`, `mandatory_tasks`, `task_citations`, `work_proposals`, `part_reservations`, `tooling_reservations`, `tech_assignments`, `hitl_reviews`, `signatures`, `work_tickets`, `agent_runs`, `agent_steps`, `kpi_snapshots`, `fleet_cost_params`, `engineers`, `evidence_views`) plus five mock-ERP support tables (`erp_inventory`, `erp_tooling`, `erp_hangar_slots`, `hangar_reservations`, `erp_technicians`). `kpi_snapshots` exists but KPIs are computed on demand. Two SQLAlchemy metadata collections (application, mock ERP) can share a database or live in two files. Postgres DDL is generated and checked in.

## 4. Canonical JSON, hashing and the signing protocol

* **Canonical JSON** (`core/canonical.py`) is RFC 8785-style: keys sorted by UTF-16 code units, no whitespace, ES6 number formatting, NaN/Infinity rejected. `payload_hash = sha256(canonical(proposal.model_dump(mode="json")))`. The browser has an identical implementation (`frontend/src/lib/canonical.ts`) and a test reproduces the backend's digest for the same evidence byte for byte.
* **Signed message** (a deliberate tightening, documented): the ASCII string `AEROMRO-v1|<DECISION>|<proposal_hash>`. Putting the decision inside the message means an APPROVE signature cannot be replayed as a REJECT. ECDSA P-256 / SHA-256; public key = SPKI base64; signature = IEEE-P1363 `r||s` (64 bytes, base64), which is exactly what browser WebCrypto emits.
* **Verification order** (`verify_signed_decision`): engineer exists (`UNKNOWN_ENGINEER`), role is certifying engineer (`ROLE_NOT_PERMITTED`), licence not expired (`LICENSE_EXPIRED`), key present/unrevoked/unexpired (`KEY_INVALID`), proposal id matches and the hash equals the **recomputed** hash (`HASH_MISMATCH`), key parses (`KEY_INVALID`), signature verifies (`BAD_SIGNATURE`).
* The browser generates a **non-extractable** key per engineer and keeps it in IndexedDB. **This is a demo stand-in for a hardware token, WebAuthn or an HSM** (see PRODUCTION_HARDENING.md). The UI only ever signs a message it built locally from a 64-lowercase-hex hash.

## 5. Audit log

`agent_steps` is append-only and hash-chained: `step_hash = SHA256(prev_hash_hex || canonical({run_id, ts, agent, kind, data}))`, genesis `0 * 64`. The public API of `AuditLog` is `append` and `verify` (plus reads). `verify` detects a modified step, a deleted row (sequence gap) and a rewritten hash or link; `/api/health` reports `degraded` when it fails. **Honest limit:** truncating the *tail* of the chain is not detectable without external anchoring of the head hash.

## 6. Interfaces

REST under `/api` (health, aircraft, telemetry, anomalies, proposals, proposal detail with evidence, `evidence-views`, `review`, tickets, engineers and key enrollment, audit and verify, KPIs, cost parameters, faults, simulator control) and a WebSocket at `/ws?topics=` with topics `telemetry.windowed` (one downsampled message per flight, 12 points), `anomaly.events` and `proposal.updates`. Per-client queues are bounded: telemetry drops the oldest message, lossless topics disconnect an overflowing client. Gate refusals are HTTP 422 `{code, message}`. The pluggable seams are `Stream` (in-process queue or Kafka), `LLM` (offline `MockLLM` or Claude), `ErpAdapter` (mock or real), the database URL and the embedder.

## 7. Threat model

**Assets:** the integrity of work tickets in the ERP; the integrity of the evidence a human reviews; the audit trail.

### Why agents cannot write tickets: four independent layers

1. **Type system.** Agents can only emit `WorkPackageProposal`, whose `status` is `Literal["DRAFT"]`; there is no ticket type an agent can construct, and `extra="forbid"` rejects smuggled fields.
2. **No write path, no credential.** Agents receive only the `MockErp` facade (tentative reservations, no method containing "confirm", "ticket" or "book"). The only code that can confirm holds and insert a ticket is `ErpBackend.confirm_holds_and_create_ticket`, which requires the ERP write credential. That credential is held only by `TicketService`. AST tests assert that no module outside `services/ticket_service.py`, `services/erp_write.py` and the composition root `services/system.py` imports the writer or the service, that the string `confirm_holds_and_create_ticket` appears only in the ERP backend and the writer, and that the graph package never imports them (it receives a `TicketPort` by injection). The credential's `repr` is `***`.
3. **Signature required and re-verified.** `TicketService.create_ticket` refuses without a signature (`NO_SIGNATURE`), refuses anything but APPROVE, and independently re-verifies the signature over the hash recomputed from the proposal it was given, so it does not trust the gate.
4. **Agents have no tools that reach it.** The LLM only returns JSON validated against narrow schemas (search queries, a short rationale); it has no tool calling, and a prompt-injection plan test shows it cannot create citations.

### Residual risks (honest)

| Risk | Status in this demo |
|---|---|
| **The demo API has no authentication.** Anyone who can reach it can mark evidence "viewed" for any engineer, inject faults, edit cost parameters and enroll keys. | **Open.** Production needs authentication, RBAC and server-bound sessions. |
| The server cannot prove a human actually read a panel; "viewed" means "kept a tab open for about 0.9 s". | **Open by nature.** It is a speed bump and an audit record, not proof of reading. |
| Audit tail truncation is undetectable without an external anchor. | **Open.** Anchor the head hash externally (RFC 3161, WORM storage). |
| The browser key is a stand-in; anyone with the browser profile can sign as that engineer. | **Open.** Use WebAuthn/HSM. |
| Mock ERP credential is enforced in the writer, not by a separate system boundary. | **Open.** Real ERP integration should enforce least privilege server-side. |
| Ticket creation is not crash-safe between the ERP write and the status update. | **Open.** Needs an outbox / idempotent reconciliation. |
| Anyone with database write access can alter rows (the chain detects it afterwards but does not prevent it). | **Open.** Enforce append-only at the database. |
| Accuracy claims (twin coverage, detector latency) are against synthetic ground truth only. | **By design.** Not evidence of real-world performance. |

## 8. Frontend component list

Two routes from one Vite bundle, served by FastAPI. `/` (story) is imported eagerly; `/console/*` is a lazy chunk; Plotly loads only where a chart is drawn; Three.js only when the 3D scene is shown (desktop, WebGL available, motion allowed).

* **Shared**: `lib/{api,ws,crypto,keystore,canonical,format,panels,types}.ts`, `hooks/{useAsync,useLive,engineer}.ts`, `components/{Plot,Modal,marks}.tsx`, design tokens in `styles.css`.
* **Console** (`Console.tsx`, calm and low-motion): `FleetPage` (aircraft selector, three live charts, grouped anomaly feed, simulator controls, fault modal), `ProposalsPage` (flight-progress strips, three tabs), `ReviewPage` (hash in 8 groups, open-issues banner, five evidence tabs with inspection stamps, digest check), `review/tabs.tsx` (Anomaly, Digital twin, Regulatory citations, Logistics, Reasoning path), `review/SignOff.tsx` and `review/useSigningKey.ts` (engineer select, demo key, decision, signing, refusal guidance), `AuditPage` (KPI ledger with formulas, editable assumptions, chain viewer with Verify now).
* **Story** (`story/`): `Story.tsx` (nine scenes, GSAP ScrollTrigger scrub + Lenis, reduced-motion static layout), `art.tsx` (procedural SVG mountains, clouds, airliner, radar), `Aircraft3D.tsx` (procedural low-poly airliner, camera path on scroll, hotspot driven by live anomaly severity), `useStoryData.ts` (live data when the backend answers, labelled recorded fixtures otherwise), `useScrollEngine.ts`, `fixtures.ts`, `story.css`.

**Not built:** the console has no "eval" page and no dead-letter-queue view (the Kafka dead-letter path is described in PRODUCTION_HARDENING.md but not implemented), and there is no LLM hallucination verifier: the "Verification" scene illustrates the structural check that exists (citations are built by code from corpus chunks; a task without a citation or an applicability pass fails validation).

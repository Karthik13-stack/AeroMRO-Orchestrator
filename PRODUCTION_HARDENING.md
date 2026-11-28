# Production hardening guide

> This project is a **synthetic-data, advisory-only demonstration**. It is **not flight-certified** and nothing here makes it suitable for real airworthiness decisions. Turning it into a real tool is a regulated engineering programme that needs a qualified compliance specialist. This document lists what the demo deliberately stands in for.

## 1. Identity, authorisation and signing

* **Authentication and RBAC.** The demo API is open. Add SSO/OIDC, server-side sessions, per-role authorisation (viewer, reviewer, certifying engineer, planner, admin) and per-resource checks. Evidence views, fault injection, cost parameters and key enrollment must be authenticated and authorised; disable `DEMO_KEY_ENROLLMENT`.
* **Replace the browser key with WebAuthn or an HSM/PKI path.** WebAuthn: use the **challenge = digest of the proposal and the decision** (`AEROMRO-v1|DECISION|hash`) so the authenticator's assertion is bound to exactly what the engineer saw; verify `clientDataJSON.challenge`, origin, RP id and signature counter server-side; require user verification. PKI/HSM path: engineers hold certificates (smartcard/token) from an organisational CA; the server validates the chain, revocation (OCSP/CRL) and key usage rather than a registered raw key. Record certificate serial numbers in the signature row.
* **Licence status** must come from the authoritative HR/licensing system, checked at signing time, not seeded rows.

## 2. Audit log

* **Database-enforced append-only.** Revoke `UPDATE`/`DELETE`/`TRUNCATE` on `agent_steps` from the application role, use a dedicated insert-only role, and add triggers that reject modification.
* **External anchoring.** Periodically publish the chain head hash to an independent system (RFC 3161 timestamp authority, a WORM bucket, a transparency log) so tail truncation and wholesale replacement become detectable.
* Retention, legal hold, export and tamper-alerting (page someone when `/api/health` turns `degraded`).

## 3. Streaming and persistence

* **Real Kafka** (Redpanda/Confluent): partition telemetry by aircraft id to preserve order, use idempotent producers and consumer groups, an at-least-once consumer with an **idempotent** warm path (the window-key dedupe already helps), a dead-letter topic for poison events, schema registry, and **persist detector baselines** (currently rebuilt from a warm-up after restart).
* Postgres/TimescaleDB for production volumes: the generated DDL is a starting point (hypertables, retention, continuous aggregates, migrations with Alembic).
* The SQLite checkpointer is single-node; use the Postgres checkpointer for multi-worker deployments.

## 4. Certified data sources and effectivity

The corpus is invented. A real deployment must ingest controlled, revision-managed manufacturer and regulator content (AMM, MPD, ADs, SBs, CMMs) from a certified source, preserve legal revision history, and model **richer effectivity** (serial ranges, configuration baselines, modification and service-bulletin status, flight-hour and calendar thresholds, repetitive intervals, alternative means of compliance). Retrieval is an aid; applicability must be reconciled against the aircraft's configuration of record.

## 5. Model governance

* The PINN and its accuracy figures are validated only against **synthetic** ground truth. Before any real use: validate against real test and in-service data, measure **p05 coverage on held-out real data** against the claimed level, characterise the operating envelope, and review the OOD fallback thresholds.
* Change control for model versions (weights are versioned and hashed; add approval, rollback and traceability to the signed proposal), drift monitoring on inputs and outputs, periodic revalidation, and documented limitations.
* The detector's thresholds were tuned on a simulator; re-tune on real baselines and quantify false-alarm and missed-detection rates operationally.

## 6. Regulator posture

Keep this an **advisory tool only**: a qualified human makes and signs every decision; the system cannot create work on its own. Engage the relevant authority and the organisation's compliance function early; software used in maintenance decision support may fall under assurance expectations (software and tool qualification, data integrity, record-keeping) that this demo does not meet. Document intended use, user qualification and failure modes.

## 7. ERP integration

Use a real adapter with **least-privilege** credentials; the write credential must live in a separate service boundary (not an in-process object). Make ticket creation **idempotent** and crash-safe with an outbox/reconciliation (the demo is not crash-safe between the ERP write and the status update). Replace soft-hold TTLs with the ERP's native reservation semantics, handle partial failures and compensating actions, and reconcile stock and duty data from systems of record.

## 8. LLM controls

Keep the LLM confined to narrow, schema-validated tasks (queries, a short narrative). Log prompts and responses (without secrets) to the audit trail, pin model versions, apply output filters, rate limit, and keep the offline deterministic backend as a fallback. Never let a model produce citations, effectivity, stock, or signatures.

## 9. Platform and operations

TLS everywhere, secrets in a vault, container hardening and image scanning, dependency pinning and SBOM, backups and disaster recovery, observability (metrics, traces, structured logs), load and soak testing (the demo has not been tested at scale), accessibility audit (not performed), cross-browser testing (only Chromium was exercised), penetration testing, and a documented incident process.

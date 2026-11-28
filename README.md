# AeroMRO-Orchestrator

**Author: G Sai Mani Karthik**

An **autonomous maintenance and airworthiness orchestration platform for aerospace, built as a decision-support system, not an autonomous maintainer.** Five agents turn a sensor anomaly into a cited, costed, *draft* work package. Only a certifying engineer's cryptographic signature, verified by a non-agent ticket service, can create a work ticket.

> **WARNING: all data, regulations, manuals, part numbers and cost figures in this project are synthetic and invented for a demonstration.**
> This is **not flight-certified software** and must not be used to make airworthiness decisions. It is advisory tooling only; any real use needs review by a qualified compliance specialist.

## What it does

```
telemetry -> [1 Ingestion & anomaly detector]  (hot path: deterministic, no LLM, never waits)
                       | AnomalyEvent  (queue/topic)
                       v
             [2 Physics-informed digital twin]  Paris-law ROM + 5-member PINN ensemble -> RUL p05/p50, OOD fallback
             [3 Compliance & retrieval (RAG)]   BM25 + vectors + rerank -> cited, effectivity-checked MandatoryTask[]
             [4 MRO operations & logistics]     mock ERP: tentative holds for parts, tools, hangar slot, technicians
                       v
             [5 Human-in-the-loop gatekeeper]   evidence + canonical hash -> LangGraph interrupt()
                       v   signed decision (ECDSA P-256)
             TicketService (not an agent)       verifies signature -> the ONLY writer of work tickets
```

Two surfaces, one process: **`/`** is the scroll story (`frontend/index.html`: parallax, shader-drawn aircraft, optional footage, live telemetry strip, isolated "inject fault" simulation) and **`/console`** is the calm operational dashboard (live readings, interactive sensor map, proposals, evidence review and signing, audit chain, KPIs). With the server stopped the story falls back to a labelled recorded loop.

**New here? Read [docs/USER_GUIDE.md](docs/USER_GUIDE.md), or run the app and open the interactive guide at `/console/learn`.**

## Links

| | |
|---|---|
| Project document (PDF) | [docs/AeroMRO_Project_Document.pdf](docs/AeroMRO_Project_Document.pdf) |
| Live application | https://aeromro-orchestrator.onrender.com (free hosting: the first visit after a quiet period can take about a minute) |
| Demonstration video (narrated) | [docs/demo/AeroMRO-demo.mp4](https://github.com/Karthik13-stack/AeroMRO-Orchestrator/raw/main/docs/demo/AeroMRO-demo.mp4) |
| Publishing the app | [docs/DEPLOY.md](docs/DEPLOY.md) |

## Quick start

| | Windows 10/11 | Linux / macOS / Git Bash |
|---|---|---|
| Prerequisites | Python 3.11+, Node 20+ on PATH | same |
| Install | `setup.bat` | `scripts/setup.sh` |
| Run | `run.bat` (opens the browser) | `scripts/run.sh` |
| Test | `run_tests.bat` (`--e2e` adds the live-server smoke test) | `scripts/test.sh` |

`setup.bat` is idempotent: it creates `.venv`, installs pinned backend deps, installs **CPU-only PyTorch** from `download.pytorch.org/whl/cpu` only if `import torch` fails, builds the frontend, creates and seeds the databases and trains the digital-twin weights (about 90 s, once). Re-running it skips everything already done. No Docker, no API keys, no internet at run time.

## 5-minute demo script

1. Open `http://127.0.0.1:8000`. The bottom strip reads **LIVE**. Scroll to the last-but-one chapter and press **Inject fault**: five stages arrive from an isolated simulation (no ticket, no audit entry), then the page scrolls to the simulated sign-off. Press **Open console**.
2. **Fleet board**: pick an aircraft and a reading tile; drag the 3D sensor map. Press **Inject fault**, choose AC-002 and *Rising strain amplitude*.
3. The AC-002 strain chart climbs, the tile and marker turn amber then red, and the anomaly feed fills. When a proposal opens the simulator pauses itself; follow **Review AC-002 ...**.
4. **Review**: note the proposal hash and open each of the five evidence tabs (each stamp fills after about a second).
5. Choose **Rohan Mehta (ENG-002)** (expired licence), create the demo key, sign: `LICENSE_EXPIRED`. Choose **Dana Whitfield (ENG-001)**, create a key, **Sign and approve**: the ticket service creates the ticket.
6. **Audit and KPIs**: the chain shows *Integrity verified*; edit an assumption and press *Recalculate*.
7. Variations: **Resume**, then inject on **AC-003** (MOD-5521), **AC-004** (SPAR-FIT-7002) or *Hydraulic pressure drift* (fixed policy, no physics model).

## Configuration

Everything has a default; copy `.env.example` to `.env` to change anything (ports, simulator speed, trigger severity, hold TTL, Anthropic key, Kafka, Postgres). With `ANTHROPIC_API_KEY` set the planning and narrative steps use Claude; the LLM never produces citations, stock levels, effectivity or signatures.

## Optional infrastructure (not needed, not exercised by the tests)

`docker-compose.yml` starts Redpanda (Kafka API) and TimescaleDB. To use them: `docker compose up -d`, `pip install -r backend/requirements-optional.txt`, set `KAFKA_BOOTSTRAP=localhost:19092` and `DATABASE_URL=postgresql+psycopg://aeromro:aeromro@localhost:5432/aeromro`, and apply `backend/app/db/ddl_postgres.sql` (generated from the models by `python -m app.db.gen_ddl`; a test asserts it is in sync). **These paths are written but have never been run.**

## Tests

`run_tests.bat` runs the backend suite (pytest) and the frontend suite (vitest). Extra scripts: `scripts/smoke_e2e.py --webcrypto` (real server, Node WebCrypto signature), `scripts/ui_e2e.py` (real Chromium), `scripts/story_e2e.py` (story page live and with the backend stopped, screenshots), `tests/parallax_regression.py` (scroll behaviour against `tests/baseline/`), `scripts/lighthouse_run.py`, `scripts/mutation_check.py` (breaks each safeguard on purpose and demands a failing test), `scripts/measure.py`. See `VERIFICATION.md` for what was run and what was not.

## Swap the hero video / change the palette

* **Footage.** None ships; the drawn scene is used. Put `runway.mp4` (idle loop) and `takeoff.mp4` (scrubbed by scroll), optionally `night.*` and `aircraft.png`, into `reference/`, complete each file's row in `reference/LICENSES.md` (unlicensed files are skipped with a warning), install ffmpeg, then `cd frontend && npm run build`. Each output must be under 10 MB. Raw files are not shipped.
* **3D aircraft.** `frontend/public/models/` holds the CC BY 4.0 airliner (credit stays on the story page); `scripts/optimize_model.mjs` rebuilds it from the source download, `frontend/src/airliner/` draws it. `?aircraft=model|drawn` forces either renderer.
* **Palette and type.** Story: the CSS variables at the top of `frontend/index.html`. Console: the variables at the top of `frontend/src/styles.css`. Fonts are bundled (`frontend/src/fonts.ts`).
* **Scroll behaviour is frozen.** After touching the story page run `tests/parallax_regression.py compare <url> tests/baseline/parallax.json` against a build that serves test media.

## Repository layout

`backend/app/` (core, hotpath, twin, rag, erp, graph, services, api, db), `backend/tests/`, `frontend/src/` (lib, hooks, components, pages, story, `__tests__`), `frontend/index.html` (story page), `frontend/console/`, `scripts/`, `tests/` (scroll baseline), `docs/screens/`, `reference/`, plus `ARCHITECTURE.md`, `KPI_FORMULAS.md`, `PRODUCTION_HARDENING.md`, `VERIFICATION.md`, `ASSETS.md`.

## Troubleshooting

* **Port in use**: `run.bat` prints a clear message; set `PORT=8010` in `.env`.
* **"Signing needs WebCrypto"**: browsers expose it only on secure origins. Use `http://localhost:8000` or `http://127.0.0.1:8000` (or HTTPS).
* **PyTorch install fails** (proxy/offline): install a CPU PyTorch into `.venv` yourself, then re-run `setup.bat`.
* **Key mismatch / `KEY_INVALID`**: the key lives in this browser's IndexedDB. If the server database was reset, press *Create and enroll key* again.
* **Reset the demo**: delete the `data/` folder and run `setup.bat` (retrains the weights).

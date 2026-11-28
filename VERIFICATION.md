# Verification record

> All data, regulations, manuals and parts are **synthetic**. This is **not flight-certified** advisory software. Run on one Windows 11 machine (Python 3.11.9, Node 24.15, headless Chromium with software WebGL).

## Frontend integration, 2026-11-28

| Check | Result |
|---|---|
| Clean copy: `setup.bat`, then `run.bat` | exit 0 (internet used for pip/npm); health ok; `/`, `/console`, `/console/proposals`, `/console/audit` 200; second `run.bat` on the same port exit 2 |
| Clean copy: `run_tests.bat --e2e` | backend 187 passed, frontend 35 passed, live-server smoke test passed |
| Scroll regression (`tests/parallax_regression.py`, desktop and 390x844, 5 % steps) | server stopped: 0 differences; server live: 0 differences (opacity, time, transforms, scroll Y all identical) |
| Original `footage_test.py` / `chapter_shots.py`, stand-in clips | all scroll, media, console and frame-time values match `tests/baseline/`; page height differs by 1 px (bundled fonts); chapter video times identical |
| `scripts/story_e2e.py` | passed: LIVE strip, five stages in order, no ticket or audit entry, console fault turns the spar amber, console route, zero console errors and failed requests when live |
| `scripts/ui_e2e.py` | passed: live tiles and chart, selection, sensor map, fault, signing, audit, KPIs, no sideways scroll |
| Range request | `206`, `content-range: bytes 0-1023/436930`, `content-type: video/mp4`, `accept-ranges: bytes` |
| Scripted scroll, no GPU | median 16.7 ms, p95 33.4 ms, max 50 ms, 0 frames over 50 ms (same as baseline) |
| First load with stand-in clips | 2.19 MB (baseline 2.09 MB; difference is the four bundled font files). `frontend/dist` without media: 2.4 MB |
| Lighthouse desktop / mobile | performance 99 / 97, accessibility 96 / 96, best practices 100 / 100, LCP 0.51 s / 2.21 s, CLS 0.009 / 0.003 |

## Recolour and interactive guide (same day)

| Check | Result |
|---|---|
| Change | graphite neutrals, off-white primary actions, amber kept for attention states, slate-to-sand sky; new `/console/learn` guide; `Guide` link in the story header |
| Scroll regression, server live and static | 0 differences beyond tolerance (largest transform difference 0.01 px) |
| `ui_e2e.py` including the guide | passed |
| `story_e2e.py` | passed |
| Frontend unit tests | 38 passed |
| Extracted v2 zip: `setup.bat`, `run_tests.bat --e2e` | setup exit 0; 187 backend and 38 frontend tests passed; the smoke test failed once on a timing race (a draft superseded before signing), the test was fixed to wait for the event queue, then passed 5 of 5 |
| Original `footage_test.py` | no console errors or failed requests; median 16.7 ms, p95 33.3 ms, max 50.1 ms, 1 frame over 50 ms in this run (0 in the earlier run; headless software rendering) |
| Lighthouse desktop / mobile | performance 99 / 97, accessibility 96 / 96, best practices 100 / 100; the dimmed unrevealed rows still fail contrast |

## Readability and scenery fixes (same day)

| Check | Result |
|---|---|
| Pending story rows | opaque with dashed edge and grey text (CSS only) instead of 35 % opacity |
| Mountain shading | slope light and snow now fade into haze below the ridge, removing the vertical stripes (shader shading only) |
| Lighthouse desktop / mobile | performance 98 / 96, accessibility 100 / 100, best practices 100 / 100; no contrast failures |
| Scroll regression and `story_e2e.py` | 0 differences beyond tolerance; passed |
| Not re-run for this change | backend, frontend unit and console browser tests (no code they cover changed) |

## 3D airliner (same day)

| Check | Result |
|---|---|
| Model | "Airbus A320", Blender Studio, CC BY 4.0: 624,350 triangles reduced to 141,008 (1.59 MB) and 46,846 for phones (0.90 MB); airline name and logos removed |
| Download added to the page | the model plus a lazy chunk of three.js (about 200 KB gzipped), loaded after the page; nothing on software rendering or data saver |
| Backend / frontend unit tests | all passed (pytest exit 0; vitest 38 passed) |
| `story_e2e.py` | passed: desktop and phone load their own model, broken file falls back to the drawn aircraft, software rendering never downloads it |
| Scroll regression; original `footage_test.py` | 0 differences beyond tolerance; no console errors or failed requests (footage mode does not load the model) |
| Scripted scroll, AMD Radeon integrated GPU (headless, 1440x900) | model: median 7.7 ms, p95 8.6 ms, max 132 ms, 2 frames over 50 ms; those two also occur with the drawn aircraft at the same scroll positions on a cold browser, and disappear on a second pass |
| Scripted scroll, software rendering | model forced: median 383 ms; drawn: 117 ms. This is why software rendering keeps the drawn aircraft |
| Lighthouse desktop / mobile (software rendering, so drawn aircraft) | performance 99 / 96, accessibility 100 / 100, best practices 100 / 100. It does not measure the model's cost |
| Not verified | a real phone, other GPUs, Safari, Firefox |

## Telemetry section and photographic sky (same day)

| Check | Result |
|---|---|
| Telemetry section | moving strain trace; "Show a fault" replays an isolated simulation's sensor trace (offline: a recorded one), labelled; amber row, chart and wing marker; writes no proposal, ticket or audit entry |
| Sky | two CC0 photographs (Poly Haven) above the horizon and for reflections; shader cloud layer below; adds about 264 KB desktop, 73 KB phone; only with the 3D model |
| Scripted scroll, AMD Radeon integrated GPU, alternating runs after a warm-up pass | drawn and model both median 6.9 ms, p95 7.0-7.1 ms, none over 50 ms |
| Software rendering, footage mode, alternating with the original zip page | both median 33.3 ms, p95 66.6 ms on a loaded machine; current had no more slow frames than the original |
| Scroll regression | 0 differences beyond tolerance |
| Lighthouse desktop / mobile (software rendering, no 3D model or photos) | performance 99 / 96, accessibility 100 / 100 |

## Final verification of the version 5 zip (fresh folder)

| Check | Result |
|---|---|
| `setup.bat` | exit 0 (internet used for packages; twin trained in 113 s) |
| `run_tests.bat --e2e` | 187 backend and 38 frontend tests passed; live-server smoke test passed |
| `scripts/ui_e2e.py` (console and guide) | passed |
| `scripts/story_e2e.py` (story page, live and server stopped) | passed |

## Earlier backend measurements (before the frontend integration; not re-run)

Produced by `scripts/measure.py` and `scripts/mutation_check.py`, synthetic ground truth only.

| Quantity | Result |
|---|---|
| Detector false alarms, nominal data (10 seeds x 260 flights, 1 % spikes, 3 % bad samples) | 0 in 156,000 windows |
| Strain-fault detection (20 runs) | 20/20; first event within 7 flights (median 6); all five phases flagged within 9 |
| Twin central estimate error vs truth (15 states) | max 2.0 %, mean 0.9 % (reduced-order model alone: max 17.9 %, mean 10.7 %) |
| p05 coverage vs truth drawn from the prior | 92.5 % (111/120) without per-component refinement; 95.0 % (38/40) with it; target 95 % |
| Retrieval recall@3 (9 labelled queries) | 1.0 for hybrid, keyword-only and vector-only; the query set is too easy to separate them |
| Mutation checks | 26 of 26 deliberately broken safeguards caught |

## Known failures and limits

* Still short of the integration brief: no landing gear in the model, tonemapped sky photographs rather than HDR lighting, glow sprites instead of post-processed bloom, no volumetric clouds or cloud shadows, no style brief photographs.
* With the server stopped the browser logs one failed `/api/health` probe per retry (backoff 2 s to 30 s).
* Live mode: pitot and tail accelerometer are not instrumented in the backend, so they show recorded values marked `rec`.
* The story's KPI chapter and chart numbers are the supplied static figures (labelled as recorded or illustrative).
* After restarting the server on an existing `data/` folder, a fault at an already-seen flight window is treated as a duplicate; delete `data/` and run `setup.bat` to reset.
* Not verified: real footage and ffmpeg encoding, a real phone, GPUs other than the one above, Safari/Firefox, screen readers, Linux scripts, Kafka, Postgres, Claude backend, mutation checks (not re-run).

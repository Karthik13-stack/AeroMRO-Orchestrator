# AeroMRO user guide

Author: G Sai Mani Karthik

> All data, regulations, manuals, parts, prices and sensor values are **synthetic**. This software is **not flight-certified**. It is decision support: it must never be used to make a real airworthiness decision.

## 1. What AeroMRO does

Unplanned faults ground aircraft. Between "a sensor looks odd" and "a technician is working on it" someone has to confirm the fault, judge how urgent it is, find the applicable manual task, and book parts, tools, a hangar slot and people. AeroMRO prepares all of that as one **draft** with its evidence, and stops. A licensed engineer reads it and signs, rejects or sends it back.

| Step | Who does it | Result |
|---|---|---|
| 1. Detect | Deterministic detector (no language model) | Anomaly event with severity ADVISORY, CAUTION or WARNING |
| 2. Estimate | Physics-informed digital twin | Remaining life: median (p50) and conservative (p05), in flight cycles |
| 3. Cite | Compliance retrieval | Applicable tasks quoted with document and revision |
| 4. Plan | Logistics planner on a mock ERP | Tentative holds on parts, tooling, hangar slot, technicians |
| 5. Compile | Orchestrator | DRAFT work package with a SHA-256 fingerprint |
| 6. Decide | **Licensed engineer** | Signed approval, rejection or change request |
| 7. Ticket | Ticket service (not an AI agent) | Work ticket, only after it verifies the signature |

Every step is written to a hash-chained audit log.

## 2. Who uses which screen

| Role | Screen | Typical question |
|---|---|---|
| Maintenance control | Fleet | Which aircraft needs attention now? |
| Planner | Proposals, Logistics tab | Are parts, slot and people really available? |
| Certifying engineer | Review and sign-off | Is the evidence good enough to release work? |
| Quality and management | Audit and KPIs | What happened, in what order, and what may it be worth? |
| New user, trainee, visitor | Guide, story page | How does this work? |

## 3. Install and run

Requirements: Windows 10 or 11, Python 3.11 or newer, Node 20 or newer. Internet is needed once, during setup.

1. Unzip `AeroMRO-Orchestrator.zip` into a folder you can write to.
2. Run `setup.bat`. The first run takes a few minutes: it installs packages, builds the web pages and trains the digital twin.
3. Run `run.bat` and keep the window open. It prints the address (default `http://127.0.0.1:8000`) and opens the browser.
4. Stop with Ctrl+C in that window.

To change the port, set `PORT=8010` in a `.env` file or in the environment.

| Address | Page |
|---|---|
| `/` | Story: a scroll tour of the pipeline |
| `/console` | Fleet board |
| `/console/proposals` | Draft work packages |
| `/console/audit` | Audit chain and KPIs |
| `/console/learn` | Interactive guide |

Linux and macOS scripts are in `scripts/` but have not been tested.

## 4. The interactive guide (`/console/learn`)

| Section | What you can do | What is real |
|---|---|---|
| Watch the pipeline | Press **Run simulation**, then select any step to see its output; the fatigue curve draws itself | The real pipeline on temporary data. No ticket, signature or audit entry |
| Use it, step by step | Follow six steps; each ticks itself and links to the right screen | Your server's current data |
| Try the detector | Play, start a fault, change drift and noise, watch the score cross the limits | An in-browser illustration using the detector's limits |
| Why signing matters | Edit the text and watch the fingerprint change | A real SHA-256 in your browser |
| Business value | Move the sliders to estimate one ticket's value | The documented KPI formulas with assumed inputs; nothing is saved |
| Roles, terms and limits | Reference tables | |

## 5. Walkthrough: from fault to signed ticket

1. Open **Fleet**. The top-right chip reads **live** and a flight number counts up.
2. Choose an aircraft card, then one of the three reading tiles. The chart shows that sensor against its own baseline; other aircraft are faint. Drag across the chart to zoom, double-click to reset.
3. Press **Inject fault**, choose **AC-002** and **Rising strain amplitude**, then **Inject**.
4. Watch the strain reading climb. The tile and the 3D marker change colour and the anomaly feed fills. Select a feed entry to jump to that sensor.
5. When the draft appears the simulator pauses itself. Press **Review AC-002 ...**.
6. Note the proposal fingerprint (eight groups). Open all five tabs and leave each open for about a second until its stamp fills:
   - **Anomaly**: what was measured and how it compares with the baseline.
   - **Digital twin**: p05 and p50 remaining life and the fatigue curve.
   - **Regulatory citations**: each task, its quoted passage, revision and applicability checks.
   - **Logistics**: holds, slot, technicians, open issues.
   - **Reasoning path**: the recorded steps.
7. Optional: choose **Rohan Mehta (ENG-002)**, create the demo key and sign. The server refuses with `LICENSE_EXPIRED`.
8. Choose **Dana Whitfield (ENG-001)**, press **Create and enroll key**, then **Sign and approve**.
9. Open **Audit and KPIs**. The chain should read **Integrity verified**. Edit an assumption and press **Recalculate**.
10. Back on Fleet, press **Resume** to continue the simulator.

**Reject** releases all holds. **Request changes** needs a note and produces a new revision that must be inspected and signed again.

## 6. The story page (`/`)

Scroll to fly through the pipeline. The bottom strip reads **LIVE** when the server is running and **RECORDED LOOP** when it is not. Pitot and tail readings are marked `rec` because the simulated fleet has no such sensors. The left wing glows amber when the live data flags a spar anomaly. **Inject fault** near the end runs the isolated simulation. **Sign as engineer** on this page is only a demonstration and creates nothing.

The airliner is a 3D model on computers with graphics acceleration (a lighter version on phones). Without it, with data saver on, or if the file cannot load, a simpler drawn aircraft is shown instead. Add `?aircraft=model` or `?aircraft=drawn` to the address to force either.

### Telemetry section

The small chart shows recent wing spar strain against the dotted normal line. Normal readings move only about 1 microstrain, so the section looks calm until something is wrong. Press **Show a fault** to replay a simulated fault in place: the reading climbs, the row and chart turn amber and a marker appears on the left wing. The strip reads **SIMULATED FAULT**; press **Back to live** to return. Nothing is saved. To flag the live feed itself, inject a fault from the console.

## 7. How to read the numbers

| Term | Meaning |
|---|---|
| Reading vs baseline | 0 % is normal for that aircraft and sensor |
| ADVISORY / CAUTION / WARNING | Increasing strength of evidence; by default CAUTION and above starts a draft |
| p05 / p50 | Plan around p05, the conservative figure; p50 is the median |
| Out of distribution | The model is outside what it was trained on and a fixed conservative rule applies |
| AOG | Aircraft on ground |
| Open issue | Something the planner could not secure; resolve before signing |
| KPI figures | Illustrative estimates from editable assumptions (`KPI_FORMULAS.md`), not savings claims |

## 8. Troubleshooting

| Symptom | What to do |
|---|---|
| "Port is already in use" | Close the other window or set another `PORT` |
| Console says disconnected | Check the `run.bat` window is still open |
| An old warning or draft is still there | It is stored in `data/`. Reject it in the review screen, or stop the app, rename the `data` folder and run `setup.bat` again |
| Injected fault produces no new draft | A draft is already open for that component, or that flight window was used in an earlier run: decide the open draft or reset `data/` |
| Signing button disabled | The line "Still needed" names what is missing |
| `KEY_INVALID` | The key lives in this browser. Create and enroll a key again |
| 3D view missing | The browser has no WebGL; use the sensor buttons below it |

## 9. From demonstration to a real operation

This is a prototype. Before any operational use it would need at least: user authentication and roles, hardware-backed signing, integration with real ERP and manual sources under change control, models validated on real fleet data, external anchoring of the audit log, security review, and acceptance by the operator's airworthiness organisation and its regulator. See `PRODUCTION_HARDENING.md`. A sensible first pilot is read-only: run it beside the existing process, compare its drafts with what engineers actually did, and measure false alarms and missed findings before relying on any of it.

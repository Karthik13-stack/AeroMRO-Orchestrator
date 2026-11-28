"""Build docs/AeroMRO_Project_Document.pdf.

    python scripts/make_project_doc.py [--live-url URL] [--video-url URL] [--drive-url URL]

Needs Playwright Chromium. Run it again whenever a link changes.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Karthik13-stack/AeroMRO-Orchestrator"
VIDEO = REPO + "/raw/main/docs/demo/AeroMRO-demo.mp4"
LIVE = "https://aeromro-orchestrator.onrender.com"
DRIVE = "https://drive.google.com/drive/folders/1nn0vquRQNaLp_zJUSFR84CTUSpt5r0A6"
OUT = ROOT / "docs" / "AeroMRO_Project_Document.pdf"


def link(url: str) -> str:
    return f'<a href="{html.escape(url)}">{html.escape(url)}</a>'


def figure(name: str, caption: str, crop: str = "") -> str:
    path = ROOT / "docs" / "screens" / name
    data = base64.b64encode(path.read_bytes()).decode()
    return f'<figure><img class="{crop}" src="data:image/png;base64,{data}" alt="{html.escape(caption)}"><figcaption>{html.escape(caption)}</figcaption></figure>'


def table(head: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{c}</th>" for c in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def build(live: str | None, video: str, drive: str | None) -> str:
    links = [["Source code (GitHub)", link(REPO)], ["Demonstration video (narrated, 2 min 50 s)", link(video)],
             ["Live application", link(live) + "<br>Free hosting: the first visit after a quiet period can take about a minute. It is a shared demonstration without login." if live else "Not published yet. Run locally (section 7) or follow " + link(REPO + "/blob/main/docs/DEPLOY.md")],
             ["User guide", link(REPO + "/blob/main/docs/USER_GUIDE.md")]]
    if drive:
        links.append(["Shared folder", link(drive)])
    today = dt.date.today().strftime("%d %B %Y")
    steps = ["Telemetry", "Anomaly detector", "Digital twin", "Compliance retrieval", "Logistics planner", "Draft package", "Licensed engineer", "Ticket service"]
    flow = '<div class="flow">' + "<span>→</span>".join(f"<b>{s}</b>" for s in steps) + "</div>"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>AeroMRO-Orchestrator: project document</title>
<style>
@page{{size:A4;margin:18mm 16mm 20mm}}
body{{font:10.5pt/1.5 "Segoe UI",Arial,sans-serif;color:#17181a;margin:0}}
h1{{font-size:28pt;line-height:1.15;margin:0 0 6pt}} h2{{font-size:15pt;border-bottom:2px solid #c9861f;padding-bottom:3pt;margin:20pt 0 8pt;break-after:avoid}}
h3{{font-size:11.5pt;margin:12pt 0 4pt;break-after:avoid}} a{{color:#14507f;word-break:break-all}}
table{{width:100%;border-collapse:collapse;margin:6pt 0}} th,td{{border:1px solid #c9ccd1;padding:5pt 7pt;text-align:left;vertical-align:top}} th{{background:#eef0f2}}
tr{{break-inside:avoid}} figure{{margin:10pt 0;break-inside:avoid}} img{{width:100%;border:1px solid #c9ccd1}} img.hero{{height:78mm;object-fit:cover}} img.wide{{height:95mm;object-fit:cover;object-position:top}} img.half{{height:70mm;object-fit:cover;object-position:top}} figcaption{{font-size:9pt;color:#555b63;margin-top:3pt}}
.cover{{break-after:page}} .sub{{font-size:13pt;color:#40454c;margin:0 0 18pt}} .note{{border-left:4px solid #c9861f;background:#fbf4e8;padding:8pt 10pt}}
.flow{{display:flex;flex-wrap:wrap;gap:5pt;align-items:center;margin:8pt 0}} .flow b{{border:1px solid #17181a;border-radius:3pt;padding:4pt 7pt;font-size:9pt}}
pre{{background:#eef0f2;padding:8pt;font-size:9.5pt;white-space:pre-wrap}} .pair{{display:grid;grid-template-columns:1fr 1fr;gap:10pt}}
</style><body>
<section class="cover">
<p style="letter-spacing:.08em;color:#8a5b12;margin:6pt 0 4pt">PROJECT DOCUMENT</p>
<h1>AeroMRO-Orchestrator</h1>
<p class="sub">From an aircraft sensor anomaly to a cited, planned, engineer-signed maintenance work ticket</p>
{table(["Item", "Link"], links)}
{figure("sky-d-000.png", "The story page: live telemetry strip, 3D aircraft and photographic sky", "hero")}
<p>Prepared by: <strong>G Sai Mani Karthik</strong> &nbsp;|&nbsp; {today}</p>
<p class="note"><strong>Demonstration only.</strong> All telemetry, manuals, regulations, part numbers, stock levels and cost figures are synthetic and invented. This software is not flight-certified and must not be used for any airworthiness decision.</p>
</section>

<h2>1. Abstract</h2>
<p>AeroMRO-Orchestrator is a working prototype of a decision-support system for aircraft maintenance, repair and overhaul (MRO). It watches simulated fleet telemetry, detects abnormal behaviour with deterministic statistics, estimates remaining useful life with a physics-informed model, retrieves the applicable maintenance tasks with citations, reserves parts, tooling, hangar time and technicians, and assembles a draft work package. The system then stops. Only a licensed engineer's cryptographic signature, checked by a separate ticket service, can create a work ticket.</p>

<h2>2. Problem and objective</h2>
<p>A fault found late can ground an aircraft. Between noticing an unusual reading and starting work, people must confirm the fault, judge urgency, find the correct manual task, check that it applies to that airframe and book resources. The objective is to prepare this evidence quickly and traceably while keeping the release decision with a qualified person.</p>

<h2>3. How it works</h2>
{flow}
{table(["Stage", "Method", "Output"], [
    ["Anomaly detector", "Rolling z-score, EWMA and CUSUM against each aircraft's own baseline; no language model", "Event with severity ADVISORY, CAUTION or WARNING"],
    ["Digital twin", "Paris-law crack-growth model with a 5-member physics-informed neural network ensemble; conservative fallback outside its range", "Remaining life, median (p50) and 5th percentile (p05)"],
    ["Compliance retrieval", "BM25 and vector search over a synthetic corpus, re-ranking, supersession and effectivity checks", "Tasks with verbatim citations"],
    ["Logistics planner", "Mock ERP with tentative, expiring holds", "Parts, tools, hangar slot, technicians"],
    ["Human gate", "LangGraph interrupt; ECDSA P-256 signature over a SHA-256 fingerprint of the proposal; evidence must be viewed", "Approve, reject or request changes"],
    ["Ticket service", "Verifies signature and licence; the only writer of tickets", "Work ticket"],
    ["Audit log", "Hash-chained, append-only", "Tamper-evident history"]])}
<p>The language-model steps run with an offline stand-in by default. Citations, stock levels, effectivity and signatures are produced by ordinary code, never by a language model. The check shown as a verifier compares each quoted passage with its source; it is not an AI fact checker.</p>

<h2>4. What the user sees</h2>
{table(["Address", "Screen", "Purpose"], [
    ["/", "Story page", "Scroll tour with a 3D airliner, live readings, a simulated fault and an isolated end-to-end simulation"],
    ["/console", "Fleet board", "Live readings, charts, 3D sensor map, anomaly feed, fault injection"],
    ["/console/proposals", "Proposals and review", "Five evidence tabs, signing, decisions"],
    ["/console/audit", "Audit and KPIs", "Chain verification and illustrative value estimates"],
    ["/console/learn", "Guide", "Animated pipeline, live checklist, detector lab, signing and value demonstrations"]])}
{figure("sky-d-fault.png", "Telemetry section replaying a simulated fault: amber reading, trace and marked left wing")}
{figure("console-fleet-anomaly.png", "Operations console after a fault injection", "wide")}
<div class="pair">{figure("console-review-twin.png", "Proposal review", "half")}{figure("console-audit-kpis.png", "Audit chain and KPI ledger", "half")}</div>
{figure("guide-pipeline.png", "Interactive guide running the real pipeline", "wide")}

<h2>5. Technology</h2>
{table(["Layer", "Tools"], [
    ["Backend", "Python 3.11, FastAPI, Uvicorn, WebSockets, SQLAlchemy, SQLite, LangGraph, PyTorch (CPU), NumPy, scikit-learn, cryptography"],
    ["Frontend", "Vite, React, TypeScript, Three.js, Plotly, WebGL shaders, WebCrypto"],
    ["Testing", "pytest, Vitest, Playwright, Lighthouse"],
    ["Packaging", "Windows setup and run scripts; Docker container, hosted on Render"]])}

<h2>6. Testing and results</h2>
<h3>Final check from a fresh copy (Windows 11, one machine)</h3>
{table(["Check", "Result"], [
    ["Setup script", "Completed"], ["Backend tests", "187 passed"], ["Frontend unit tests", "38 passed"],
    ["Live-server smoke test", "Passed"], ["Browser tests: story page, console and guide", "Passed"]])}
<h3>Page quality and performance</h3>
{table(["Measure", "Result"], [
    ["Lighthouse, desktop / mobile (without the 3D model)", "Performance 99 / 96, accessibility 100 / 100"],
    ["Scripted scroll with 3D model, AMD integrated graphics, after a warm-up pass", "Median 6.9 ms, 95th percentile about 7 ms"],
    ["Story scroll behaviour against the supplied design", "No differences beyond tolerance"]])}
<h3>Model behaviour on synthetic data (measured earlier in development, not repeated for this version)</h3>
{table(["Quantity", "Result"], [
    ["Detector false alarms on nominal data", "0 in 156,000 windows"], ["Strain-fault detection", "20 of 20 runs; first event within 7 flights"],
    ["Twin central estimate error against synthetic truth", "Maximum 2.0 %, mean 0.9 %"], ["Coverage of the conservative bound", "92.5 % without and 95.0 % with per-component refinement (target 95 %)"]])}
<p>These figures describe behaviour against synthetic ground truth. They say nothing about performance on real aircraft.</p>

<h2>7. Running the project</h2>
<p>Requirements: Windows 10 or 11, Python 3.11 or newer, Node 20 or newer, internet access for the first setup.</p>
<pre>git clone {REPO}.git
cd AeroMRO-Orchestrator
setup.bat
run.bat</pre>
<p>Then open the address printed by <code>run.bat</code> (by default http://127.0.0.1:8000). Publishing options are described in docs/DEPLOY.md.</p>

<h2>8. Limitations and next steps</h2>
<ul>
<li>No user login; the browser signing key stands in for a hardware token. A public instance is a shared, open demonstration.</li>
<li>The hosted copy runs on a small free server: it sleeps when unused, resets its data on restart, takes under a minute to run a simulation, and skips per-component refinement of the life estimate (92.5 % instead of 95 % coverage on synthetic data).</li>
<li>Only the wing spar fitting has a physics model; other components use a fixed conservative rule.</li>
<li>All data and documents are synthetic. Real use would need validation on real data, integration with approved sources, security review, certification and regulator acceptance.</li>
<li>The 3D aircraft has no landing gear; the clouds below it are computer-drawn. A real phone, Safari and Firefox have not been tested.</li>
<li>Next: authentication and roles, validation on real fleet data, read-only pilot beside an existing maintenance process, external anchoring of the audit log.</li>
</ul>

<h2>9. Credits and licences</h2>
{table(["Asset or aid", "Source and licence"], [
    ["3D aircraft", '"Airbus A320" by Blender Studio, ' + link("https://sketchfab.com/3d-models/airbus-a320-d3b0dc06ae174031b87403144b15de61") + ", CC BY 4.0; livery removed, simplified, compressed. Airbus and A320 are the manufacturer's marks; no affiliation is implied."],
    ["Sky photographs", "Qwantani Sunset and Moonrise (Pure Sky), Greg Zaal and Jarod Guest, Poly Haven, CC0"],
    ["Fonts", "Chakra Petch, Instrument Sans, JetBrains Mono; SIL Open Font License 1.1"],
    ["Interface clean-up method", "unslop by Damir Sokolovsky, CC BY 4.0"],
    ["Video narration", "Piper text-to-speech voice en_US-ljspeech-high, public-domain LJ Speech dataset"]])}
</body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live-url", default=LIVE)
    ap.add_argument("--video-url", default=VIDEO)
    ap.add_argument("--drive-url", default=DRIVE)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        page_file = Path(tmp) / "doc.html"
        page_file.write_text(build(a.live_url, a.video_url, a.drive_url), encoding="utf-8")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.goto(page_file.as_uri(), wait_until="load")
            page.pdf(path=str(OUT), format="A4", print_background=True, prefer_css_page_size=True, display_header_footer=True,
                     header_template="<span></span>", margin={"top": "18mm", "bottom": "20mm", "left": "16mm", "right": "16mm"},
                     footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#666">AeroMRO-Orchestrator · synthetic demonstration · page <span class="pageNumber"></span> of <span class="totalPages"></span></div>')
            browser.close()
    print(OUT, f"{OUT.stat().st_size / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

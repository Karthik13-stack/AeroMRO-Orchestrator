"""Real-browser test of the story page, with the backend running and with it stopped. Needs a built frontend.

Live:    strip says LIVE, sensors come from the feed, an injected console fault turns the spar amber,
         "Inject fault" shows all five stages in order and scrolls to sign-off, no ticket appears,
         "Open console" reaches /console, zero console errors and zero failed requests.
Offline: the page is served statically with no API: RECORDED LOOP, "recorded demo", fixtures play.
Also: reduced motion, 390x844, screenshots in docs/screens/.
"""
from __future__ import annotations

import subprocess
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

from browser_common import ROOT, SHOTS, free_port, server

PCTS = (0, 15, 30, 45, 60, 75, 90, 100)


def check(cond: bool, msg: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        raise SystemExit(f"story test failed: {msg}")


def watch(page, log: dict) -> None:
    def console(m):
        if m.type == "error" and "GPU stall" not in m.text:
            log["console"].append(m.text)
    page.on("console", console)
    page.on("pageerror", lambda e: log["console"].append(f"pageerror {e}"))
    page.on("response", lambda r: r.status >= 400 and log["failed"].append(f"{r.status} {r.url}"))
    # a media request cancelled by closing or seeking is not a failure
    page.on("requestfailed", lambda r: "ERR_ABORTED" not in str(r.failure) and log["failed"].append(f"{r.failure} {r.url}"))
    page.on("request", lambda r: log["requests"].append(r.url))


def text(page, sel: str) -> str:
    return page.locator(sel).inner_text()


def shots(page, tag: str) -> None:
    total = page.evaluate("document.documentElement.scrollHeight-innerHeight")
    for pct in PCTS:
        page.evaluate(f"scrollTo(0,{total * pct / 100})")
        page.wait_for_timeout(1800)
        page.screenshot(path=str(SHOTS / f"{tag}-{pct:03d}.png"))


def run_inject(page) -> list[int]:
    """Click the story's Inject button and record the order in which the five steps light up."""
    page.evaluate("""()=>{window.__order=[];const li=[...document.querySelectorAll('#steps li')];
      new MutationObserver(()=>li.forEach((x,i)=>{if(x.classList.contains('on')&&!window.__order.includes(i))window.__order.push(i)}))
      .observe(document.getElementById('steps'),{subtree:true,attributes:true,attributeFilter:['class']})}""")
    page.locator("#sim").scroll_into_view_if_needed()
    page.locator("#inject").click()
    page.wait_for_function("window.__order.length===5 && !document.getElementById('inject').disabled", timeout=90000)
    page.wait_for_function("Math.abs(document.getElementById('s7').getBoundingClientRect().top) < innerHeight*0.6", timeout=15000)
    return page.evaluate("window.__order")


def live(pw) -> None:
    print("== backend running")
    with server(interval="0.3") as (base, _), httpx.Client(base_url=base, timeout=30) as api:
        browser = pw.chromium.launch()
        # desktop runs last: it injects a real fault, after which the simulator pauses on the draft
        for tag, vp in (("mobile", {"width": 390, "height": 844}), ("desktop", {"width": 1440, "height": 900})):
            log = {"console": [], "failed": [], "requests": []}
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            watch(page, log)
            # the test browser renders in software, where the page keeps the drawn aircraft unless asked
            page.goto(base + "/?aircraft=model", wait_until="load")
            page.wait_for_function("document.querySelector('.live>span').textContent==='LIVE'", timeout=15000)
            check(True, f"{tag}: strip shows LIVE")
            strain = float(text(page, "#l1"))
            check(200 < strain < 400, f"{tag}: spar strain comes from the feed ({strain:.0f} microstrain, recorded loop is above 780)")
            first = text(page, "#l3")
            page.wait_for_function("f => document.getElementById('l3').textContent !== f", arg=first, timeout=10000)
            check(True, f"{tag}: live values advance")
            check(text(page, "#sim .badge") == "LIVE SIMULATION", f"{tag}: simulation badge is live")
            points = page.evaluate("document.getElementById('sparkline').getAttribute('points')")
            page.wait_for_function("p => document.getElementById('sparkline').getAttribute('points') !== p", arg=points, timeout=10000)
            check(True, f"{tag}: the strain trace moves with the live feed")
            counts = lambda: (len(api.get("/api/tickets").json()), len(api.get("/api/proposals").json()), api.get("/api/audit", params={"limit": 1}).json()["total"])  # noqa: E731
            untouched = counts()
            page.locator("#demofault").evaluate("b => b.click()")
            page.wait_for_function("document.querySelector('[data-k=spar]').classList.contains('hot') && document.querySelector('.live>span.ok').textContent==='SIMULATED FAULT'", timeout=60000)
            check(counts() == untouched, f"{tag}: 'Show a fault' flags the spar, labelled simulated, and writes nothing")
            page.locator("#demofault").evaluate("b => b.click()")
            page.wait_for_function("!document.querySelector('[data-k=spar]').classList.contains('hot') && document.querySelector('.live>span.ok').textContent==='LIVE'", timeout=15000)
            check(True, f"{tag}: 'Back to live' restores the live readings")
            page.wait_for_function("document.documentElement.dataset.aircraft==='model' && window.__noPlane===1", timeout=90000)
            want = "airliner-low.glb" if tag == "mobile" else "airliner-high.glb"
            check([u.split("/")[-1] for u in log["requests"] if u.endswith(".glb")] == [want], f"{tag}: 3D airliner shown, loaded {want}")
            before = (len(api.get("/api/tickets").json()), api.get("/api/audit", params={"limit": 1}).json()["total"])
            order = run_inject(page)
            steps = page.locator("#steps li").all_inner_texts()
            check(order == [0, 1, 2, 3, 4], f"{tag}: five stages appeared in order {order}")
            for s in steps:
                print("        ", s)
            check("DRAFT" in steps[3] and "RUL p50" in steps[1], f"{tag}: stages carry real pipeline results")
            after = (len(api.get("/api/tickets").json()), api.get("/api/audit", params={"limit": 1}).json()["total"])
            check(before == after, f"{tag}: no ticket and no audit entry from the simulation {before} -> {after}")
            page.locator("#sign").click()
            page.wait_for_function("document.getElementById('hash').textContent.startsWith('SEALED (simulated)')")
            check(len(api.get("/api/tickets").json()) == before[0], f"{tag}: story sign-off is labelled simulated and creates nothing")
            shots(page, f"story-live-{tag}")
            check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"), f"{tag}: no sideways scroll")
            if tag == "desktop":
                check(not page.evaluate("document.querySelector('[data-k=spar]').classList.contains('hot')"), "spar is not amber on nominal data")
                api.post("/api/faults", json={"aircraft_id": "AC-002", "kind": "strain_amplitude"}).raise_for_status()
                page.wait_for_function("document.querySelector('[data-k=spar]').classList.contains('hot')", timeout=60000)
                score = float(text(page, "#l4"))
                check(score > 0.2, f"real fault turns the spar sensor amber (anomaly {score:.2f})")
                y = page.evaluate("(()=>{const r=document.getElementById('s2').getBoundingClientRect();return scrollY+r.top+r.height*0.2})()")
                page.evaluate(f"scrollTo(0,{y})")
                page.wait_for_function("window.__hot > 0.8", timeout=30000)
                check(True, "3D scene hotspot follows the live flag, even early in the chapter")
                page.screenshot(path=str(SHOTS / "story-live-desktop-spar-flagged.png"))
                page.evaluate("scrollTo(0,0)")
                page.locator('nav a[href="/console"]').click()
                page.wait_for_url("**/console")
                page.get_by_role("heading", name="Fleet board").wait_for(timeout=15000)
                check(True, "'Open console' reaches /console")
                page.wait_for_timeout(1500)
            check(not log["console"], f"{tag}: zero console errors {log['console'][:3]}")
            check(not log["failed"], f"{tag}: zero failed requests {log['failed'][:3]}")
            outside = [u for u in log["requests"] if not u.startswith((base, "data:", "blob:"))]
            check(not outside, f"{tag}: no request leaves this server {outside[:3]}")
            ctx.close()
        log = {"console": [], "failed": [], "requests": []}
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        page = ctx.new_page()
        watch(page, log)
        page.goto(base + "/", wait_until="load")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(SHOTS / "story-live-reduced-motion-top.png"))
        check(page.evaluate("document.body.classList.contains('static')") and not log["console"], "reduced motion: static layout, no errors")
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.route("**/models/*.glb", lambda route: route.fulfill(status=200, body=b"not a model"))
        page.goto(base + "/?aircraft=model", wait_until="load")
        page.wait_for_function("document.documentElement.dataset.aircraft==='drawn'", timeout=60000)
        check(page.evaluate("!window.__noPlane && !document.querySelector('#air')"), "broken model file: the drawn aircraft stays")
        ctx.close()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        seen: list[str] = []
        page.on("request", lambda r: seen.append(r.url))
        page.goto(base + "/", wait_until="load")
        page.wait_for_function("document.documentElement.dataset.aircraft==='drawn'", timeout=60000)
        check(not any(u.endswith(".glb") for u in seen), "software rendering: drawn aircraft, model not downloaded")
        ctx.close()
        browser.close()


def offline(pw) -> None:
    print("== backend stopped (static file server only)")
    port = free_port()
    proc = subprocess.Popen(["node", str(ROOT / "frontend" / "scripts" / "serve.mjs"), str(ROOT / "frontend" / "dist"), str(port)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                httpx.get(base + "/", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        browser = pw.chromium.launch()
        for tag, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
            log = {"console": [], "failed": [], "requests": []}
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            watch(page, log)
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(1500)
            check(text(page, ".live>span.ok") == "RECORDED LOOP" and float(text(page, "#l1")) > 780, f"{tag}: recorded loop, labelled")
            check(text(page, "#sim .badge") == "RECORDED DEMO", f"{tag}: simulation labelled recorded demo")
            page.locator("#demofault").evaluate("b => b.click()")
            page.wait_for_function("document.querySelector('[data-k=spar]').classList.contains('hot') && document.querySelector('.live>span.ok').textContent==='RECORDED DEMO FAULT'", timeout=30000)
            check(True, f"{tag}: offline fault demo is labelled recorded")
            page.locator("#demofault").evaluate("b => b.click()")
            check(run_inject(page) == [0, 1, 2, 3, 4], f"{tag}: recorded fixtures play in order")
            shots(page, f"story-offline-{tag}")
            unexpected = [f for f in log["failed"] if "/api/health" not in f]
            check(not unexpected, f"{tag}: the only failed request is the API probe {unexpected[:3]}")
            print(f"         expected offline noise: {len(log['failed'])} failed probe(s), {len(log['console'])} console line(s)")
            check(all("404" in c for c in log["console"]), f"{tag}: no other console errors {log['console'][:3]}")
            ctx.close()
        browser.close()
    finally:
        proc.terminate()


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        live(pw)
        offline(pw)
    print("\nSTORY E2E PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Real-browser (Playwright + Chromium) test of the console against a live server.

Charts render, fault injection, proposal inbox, inspection stamps, WebCrypto key creation in IndexedDB, a deliberately
refused signature (expired licence), a real signed approval, audit verified, KPI recalculation, mobile viewport (no sideways
scroll), and zero unexpected console errors. Screenshots go to docs/screens/.
"""
from __future__ import annotations

import sys
import time

from playwright.sync_api import expect, sync_playwright

from browser_common import SHOTS, server

errors: list[str] = []
refusals = 0


def shot(page, name: str, **kw) -> None:
    """Headless Chromium occasionally fails a capture with 'Unable to capture screenshot'; retry instead of failing the run."""
    for attempt in range(4):
        try:
            page.screenshot(path=str(SHOTS / name), **kw)
            return
        except Exception as exc:  # noqa: BLE001
            if attempt == 3:
                raise
            print(f"  (screenshot {name} retry {attempt + 1}: {str(exc).splitlines()[0][:60]})")
            page.wait_for_timeout(700)


def check(cond: bool, msg: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        raise SystemExit(f"UI test failed: {msg}")


def open_all_tabs(page) -> None:
    for name in ["Anomaly", "Digital twin", "Regulatory citations", "Logistics", "Reasoning path"]:
        page.get_by_role("tab", name=name).click()
        page.get_by_role("tab", name=name).get_by_role("img", name="inspected", exact=True).wait_for(timeout=8000)


def main() -> int:
    global refusals
    SHOTS.mkdir(parents=True, exist_ok=True)
    with server(interval="0.05") as (base, _), sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()

        def on_console(m):
            global refusals
            if m.type in ("error", "warning"):
                if "GPU stall due to ReadPixels" in m.text:  # software-GL driver note caused by taking screenshots
                    return
                if "422" in m.text:  # the deliberate refusal (expired licence) is logged by the browser
                    refusals += 1
                else:
                    errors.append(f"{m.type}: {m.text}")
        page.on("console", on_console)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        page.goto(f"{base}/console")
        page.get_by_role("heading", name="Fleet board").wait_for()
        page.locator(".js-plotly-plot").first.wait_for(timeout=15000)
        check(page.locator(".tile").count() == 3 and page.locator(".js-plotly-plot").count() == 1, "three live readings and the selected chart")
        page.locator(".viewer canvas").wait_for(timeout=15000)
        check(True, "3D sensor map rendered")
        first = page.locator(".tile").first.inner_text()
        page.wait_for_function("t => document.querySelector('.tile').innerText !== t", arg=first, timeout=10000)
        check(True, "reading tiles update from the live feed")
        last_x = "() => document.querySelector('.js-plotly-plot').data.at(-1).x.at(-1)"
        x0 = page.evaluate(last_x)
        page.wait_for_function(f"x => ({last_x})() > x", arg=x0, timeout=10000)
        check(True, "chart advances with live flights")
        page.locator(".tile", has_text="Hydraulic").click()
        page.get_by_role("heading", name="Hydraulic pump 1: pressure").wait_for()
        check(True, "selecting a reading switches the chart")
        page.get_by_role("tab", name="AC-003").click()
        page.get_by_text("AC-003-HYD-PUMP-1", exact=False).wait_for()
        check(True, "selecting an aircraft switches the chart")
        page.wait_for_timeout(600)
        shot(page, "console-fleet.png", full_page=True)
        page.get_by_role("tab", name="AC-001").click()

        page.get_by_role("button", name="Inject fault").click()
        page.get_by_role("dialog").get_by_role("button", name="Inject").click()
        page.get_by_text("Simulator paused").wait_for(timeout=60000)
        check(True, "fault injected; the simulator paused itself when a proposal opened")
        page.get_by_role("heading", name="Wing spar fitting: strain amplitude").wait_for()
        page.locator(".tile.CAUTION, .tile.WARNING").first.wait_for(timeout=10000)
        check(True, "the faulted sensor tile turns amber or red")
        page.locator(".tile", has_text="Hydraulic").click()
        page.locator(".feed-item").first.click()
        page.get_by_role("heading", name="Wing spar fitting: strain amplitude").wait_for()
        check(True, "selecting an anomaly charts that sensor")
        page.wait_for_timeout(800)
        shot(page, "console-fleet-anomaly.png", full_page=True)
        page.get_by_role("link", name="Review AC-001", exact=False).first.wait_for()
        check(True, "fleet board links straight to the draft proposal")

        page.get_by_role("navigation", name="Console").get_by_role("link", name="Proposals").click()
        strip = page.locator("a.strip").first
        strip.wait_for(timeout=20000)
        check("Awaiting signature" in page.locator(".tab[aria-selected=true]").inner_text(), "proposal in the 'Awaiting signature' inbox")
        shot(page, "console-proposals.png")
        strip.click()
        page.get_by_label("Proposal hash", exact=False).first.wait_for()

        sign = page.get_by_role("button", name="Sign and approve")
        check(sign.is_disabled(), "sign button disabled before any evidence is inspected")
        check("Regulatory citations" in page.locator("#need-line").inner_text(), "need-line names the unstamped tabs")

        # --- refused signature: ENG-002 has an EXPIRED licence
        page.get_by_label("Engineer").select_option("ENG-002")
        open_all_tabs(page)
        page.get_by_role("button", name="Create and enroll key").click()
        page.get_by_text("Key stored in this browser").wait_for(timeout=10000)
        expect(sign).to_be_enabled(timeout=10000)  # waits for the registered fingerprint to reload
        check(True, "sign enabled after all tabs stamped and a key is enrolled")
        shot(page, "console-review-twin.png", full_page=False)
        sign.click()
        page.get_by_text("LICENSE_EXPIRED").wait_for(timeout=10000)
        check(True, "expired-licence signature refused by the server")
        shot(page, "console-review-refused.png", full_page=True)

        # --- real signed approval by the licensed engineer
        page.get_by_label("Engineer").select_option("ENG-001")
        open_all_tabs(page)
        page.get_by_role("button", name="Create and enroll key").click()
        page.get_by_text("Key stored in this browser").wait_for(timeout=10000)
        page.get_by_role("tab", name="Regulatory citations").click()
        shot(page, "console-review-citations.png")
        page.get_by_role("tab", name="Reasoning path").click()
        shot(page, "console-review-reasoning.png")
        sign.click()
        page.get_by_text("Approved and signed").wait_for(timeout=15000)
        check(True, "licensed engineer's WebCrypto-signed approval accepted, ticket issued")
        shot(page, "console-review-approved.png", full_page=True)

        # --- audit + KPIs
        page.get_by_role("link", name="Audit and KPIs").click()
        page.get_by_text("Integrity verified").wait_for(timeout=10000)
        check(True, "audit chain shows 'Integrity verified'")
        before = page.locator("table[aria-label='KPI ledger'] tr", has_text="Cost saved").first.inner_text()
        page.get_by_label("aog cost per hour (USD/h)").fill("30000")
        page.get_by_role("button", name="Recalculate").click()
        time.sleep(1.0)
        after = page.locator("table[aria-label='KPI ledger'] tr", has_text="Cost saved").first.inner_text()
        check(before != after, "KPI ledger recalculated after editing an assumption")
        shot(page, "console-audit-kpis.png", full_page=True)

        # --- interactive guide
        page.get_by_role("navigation", name="Console").get_by_role("link", name="Guide").click()
        page.get_by_role("heading", name="How AeroMRO works").wait_for()
        page.get_by_text("6 of 6 done").wait_for(timeout=15000)
        check(True, "guide checklist reflects the real fault, draft, evidence, signature and audit")
        tickets = len(page.request.get(f"{base}/api/tickets").json())
        steps = page.request.get(f"{base}/api/audit?limit=1").json()["total"]
        page.get_by_role("button", name="Run simulation").click()
        page.wait_for_function("document.querySelectorAll('.pipeline li.done').length === 5", timeout=90000)
        check(True, "guide pipeline animates through all five real stages")
        page.locator(".pipeline button", has_text="Estimate").click()
        page.locator(".learn-chart .draw").wait_for()
        page.wait_for_timeout(1600)
        shot(page, "guide-pipeline.png")
        page.locator(".pipeline button", has_text="Check").click()
        page.get_by_text("quotes match their source").wait_for()
        check(len(page.request.get(f"{base}/api/tickets").json()) == tickets and page.request.get(f"{base}/api/audit?limit=1").json()["total"] == steps,
              "guide simulation added no ticket and no audit entry")
        page.locator("#detector").get_by_role("button", name="Start a fault now").click()
        page.locator("#detector").get_by_role("button", name="Play").click()
        page.locator("#detector .sev.WARNING").wait_for(timeout=40000)
        check(True, "detector lab escalates to WARNING after a fault")
        page.locator("#detector").scroll_into_view_if_needed()
        page.wait_for_timeout(600)
        shot(page, "guide-detector.png")
        page.get_by_label("Work package text").fill("Inspect left wing spar fitting. Hangar bay 4. Technicians: 2.")
        page.get_by_text("Does not match the signed original").wait_for()
        check(True, "hash lab shows a one-character edit breaking the signature")
        saving = page.locator("#value .bigstat").inner_text()
        page.get_by_label("Planned hangar hours", exact=False).fill("60")
        check(page.locator("#value .bigstat").inner_text() != saving, "value calculator responds to its sliders")
        page.evaluate("scrollTo(0,0)")
        page.wait_for_timeout(500)
        shot(page, "guide-full.png", full_page=True)

        # --- mobile
        m = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mp = m.new_page()
        mp.on("console", lambda msg: errors.append(f"mobile {msg.type}: {msg.text}") if msg.type == "error" else None)
        for path in ("/console", "/console/proposals", "/console/audit", "/console/learn", "/"):
            mp.goto(f"{base}{path}")
            mp.wait_for_timeout(1200)
            sw = mp.evaluate("document.documentElement.scrollWidth")
            check(sw <= 391, f"mobile {path}: no sideways scroll (scrollWidth {sw})")
        mp.goto(f"{base}/console")
        mp.wait_for_timeout(1500)
        shot(mp, "console-mobile-fleet.png", full_page=True)
        browser.close()

    check(refusals <= 1, f"at most one browser-logged 422 (the deliberate refusal): {refusals}")
    check(not errors, f"zero unexpected console errors {errors[:5] if errors else ''}")
    print("\nUI E2E PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

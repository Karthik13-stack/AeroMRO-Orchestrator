"""Record the narrated demo video from the real running app.

    python scripts/demo_video.py <base_url> <voice.onnx> <python-with-piper> <ffmpeg> <work_dir> <out.mp4>

Start the app on a FRESH data folder first. Needs Playwright Chromium and a GPU (the 3D scene is recorded).
Narration voice: Piper "en_US-ljspeech-high" (trained on the public-domain LJ Speech dataset), generated offline.
"""
from __future__ import annotations

import array
import base64
import subprocess
import sys
import time
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

W, H = 1536, 864

SCENES: list[tuple[str, str]] = [
    ("intro", "This is Aero M R O Orchestrator. It turns an unusual sensor reading into a cited, planned, draft work package, and then waits for a licensed engineer to sign it. All data in this demonstration is synthetic, and the software is not flight certified."),
    ("telemetry", "The story page is connected to the live backend. Every sensor streams, and the wing spar strain is plotted against its normal level. Pressing show a fault replays an isolated simulation. The strain climbs, the detector flags it, and the left wing is marked on the three D aircraft."),
    ("pipeline", "Next, a physics informed digital twin projects the crack forward and estimates the remaining useful life. A retrieval agent attaches a manual citation to every task. A logistics agent checks parts, tooling, the hangar slot and the crew. Each claim is then checked against its source."),
    ("signoff", "Nothing is issued on its own. On this page the signature is only a demonstration. Real work tickets are created in the operations console, after a verified signature."),
    ("fleet", "This is the console. Let us inject a fault into aircraft two. The readings update live. The detector compares each flight with that aircraft's own baseline, the sensor turns amber and then red, and a draft proposal is created."),
    ("review", "The engineer opens the proposal and inspects all five kinds of evidence: the anomaly, the digital twin, the regulatory citations, the logistics plan, and the recorded reasoning steps."),
    ("sign", "The signature covers the exact fingerprint of the proposal. With an enrolled key, a certifying engineer signs and approves, and the ticket service creates the work ticket."),
    ("audit", "Every step is written to a hash chained audit log, so later changes are visible. The key performance figures are illustrative estimates, driven by assumptions that you can edit."),
    ("guide", "An interactive guide teaches the whole system. Here the real pipeline runs on temporary data, step by step, without creating any ticket. You can also try the detector, and see why signing matters."),
    ("outro", "Aero M R O Orchestrator keeps the human in charge. The source code and the project document are available in the Git Hub repository. Thank you for watching."),
]

CURSOR = """addEventListener('DOMContentLoaded',()=>{const d=document.createElement('div');
d.style.cssText='position:fixed;left:-40px;top:-40px;width:22px;height:22px;margin:-11px;border-radius:50%;border:2px solid #fff;background:rgba(242,169,59,.55);z-index:2147483647;pointer-events:none;transition:transform .15s';
document.body.appendChild(d);addEventListener('mousemove',e=>{d.style.left=e.clientX+'px';d.style.top=e.clientY+'px'},true);
addEventListener('mousedown',()=>d.style.transform='scale(1.8)',true);addEventListener('mouseup',()=>d.style.transform='scale(1)',true)})"""


def narrate(python: str, voice: str, work: Path) -> dict[str, tuple[Path, float]]:
    out = {}
    for name, text in SCENES:
        path = work / f"{name}.wav"
        subprocess.run([python, "-I", "-m", "piper", "-m", voice, "-f", str(path)], input=text, text=True, encoding="utf-8", check=True, capture_output=True)
        with wave.open(str(path)) as w:
            out[name] = (path, w.getnframes() / w.getframerate())
        print(f"voice {name}: {out[name][1]:.1f}s")
    return out


class Stage:
    def __init__(self, page, base: str):
        self.p, self.base = page, base

    def wait(self, seconds: float):
        end = time.time() + seconds
        while time.time() < end:
            self.p.wait_for_timeout(80)

    def anchor(self, section: str, frac: float | None = None) -> float:
        js = "([id,f])=>{const r=document.getElementById(id).getBoundingClientRect();return scrollY+r.top+(f===null?r.height/2-innerHeight/2:innerHeight*f)}"
        return self.p.evaluate(js, [section, frac])

    def glide(self, y: float, seconds: float):
        start = self.p.evaluate("scrollY")
        t0 = time.time()
        while (k := (time.time() - t0) / seconds) < 1:
            self.p.evaluate(f"scrollTo(0,{start + (y - start) * (k * k * (3 - 2 * k))})")
            self.p.wait_for_timeout(30)
        self.p.evaluate(f"scrollTo(0,{y})")

    def tap(self, locator, settle: float = 0.6):
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        self.p.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=22)
        self.wait(0.25)
        locator.click()
        self.wait(settle)

    # ---- one method per scene
    def intro(self):
        self.wait(7)
        self.glide(self.anchor("s2", 0.2), 6)

    def telemetry(self):
        self.glide(self.anchor("s2", 0.62), 2)
        self.wait(4)
        self.tap(self.p.locator("#demofault"))
        self.p.mouse.move(1100, 700, steps=20)
        self.wait(10)

    def pipeline(self):
        self.p.locator("#demofault").evaluate("b => b.textContent === 'Back to live' && b.click()")
        for section, hold in (("s3", 3.0), ("s4", 2.6), ("s5", 2.6), ("s6", 3.2)):
            self.glide(self.anchor(section, 0.75), 1.6)
            self.glide(self.anchor(section, 1.15), hold)

    def signoff(self):
        self.glide(self.anchor("s7"), 2.5)
        self.wait(1.5)
        self.tap(self.p.locator("#sign"), 3)

    def fleet(self):
        self.p.goto(self.base + "/console")
        self.p.locator(".viewer canvas").wait_for(timeout=30000)
        self.wait(2)
        self.tap(self.p.get_by_role("tab", name="AC-002"))
        self.tap(self.p.get_by_role("button", name="Inject fault"))
        self.p.locator("#fault-ac").select_option("AC-002")
        self.wait(0.8)
        self.tap(self.p.get_by_role("dialog").get_by_role("button", name="Inject"))
        self.p.get_by_role("link", name="Review AC-002", exact=False).first.wait_for(timeout=60000)
        self.wait(3)
        self.glide(520, 2)
        self.wait(2)
        self.glide(0, 1.2)

    def review(self):
        self.tap(self.p.get_by_role("link", name="Review AC-002", exact=False).first, 1.5)
        for name in ("Anomaly", "Digital twin", "Regulatory citations", "Logistics", "Reasoning path"):
            tab = self.p.get_by_role("tab", name=name)
            self.tap(tab, 0.4)
            tab.get_by_role("img", name="inspected", exact=True).wait_for(timeout=10000)
            self.glide(330, 0.9)
            self.wait(1.0)
            self.glide(0, 0.5)

    def sign(self):
        self.p.locator("#sign-off").scroll_into_view_if_needed()
        self.wait(1.5)
        self.tap(self.p.get_by_role("button", name="Create and enroll key"))
        self.p.get_by_text("Key stored in this browser").wait_for(timeout=15000)
        button = self.p.get_by_role("button", name="Sign and approve")
        for _ in range(100):
            if button.is_enabled():
                break
            self.wait(0.1)
        self.tap(button)
        self.p.get_by_text("Approved and signed").wait_for(timeout=20000)
        self.wait(3)

    def audit(self):
        self.tap(self.p.get_by_role("navigation", name="Console").get_by_role("link", name="Audit and KPIs"))
        self.p.get_by_text("Integrity verified").wait_for(timeout=15000)
        self.wait(3)
        self.glide(500, 3)
        self.wait(3)

    def guide(self):
        self.tap(self.p.get_by_role("navigation", name="Console").get_by_role("link", name="Guide"))
        self.p.evaluate("scrollTo(0,0)")
        self.wait(1)
        self.tap(self.p.get_by_role("button", name="Run simulation"))
        self.glide(520, 1.2)
        self.p.wait_for_function("document.querySelectorAll('.pipeline li.done').length === 5", timeout=90000)
        self.tap(self.p.locator(".pipeline button", has_text="Estimate"), 2)
        self.glide(760, 1.5)
        self.wait(2)
        self.p.locator("#detector").evaluate("e => e.scrollIntoView({behavior:'smooth'})")
        self.wait(1.2)
        self.tap(self.p.locator("#detector").get_by_role("button", name="Start a fault now"), 0.3)
        self.tap(self.p.locator("#detector").get_by_role("button", name="Play"), 4)

    def outro(self):
        self.p.goto(self.base + "/?aircraft=model")
        self.p.wait_for_function("document.documentElement.dataset.aircraft", timeout=60000)
        self.glide(self.anchor("cta"), 4)
        self.wait(4)


def mix(voices: dict[str, tuple[Path, float]], starts: dict[str, float], total: float, out: Path):
    with wave.open(str(next(iter(voices.values()))[0])) as w:
        rate = w.getframerate()
    track = array.array("h", bytes(2 * int(total * rate + rate)))
    for name, (path, _) in voices.items():
        with wave.open(str(path)) as w:
            data = array.array("h", w.readframes(w.getnframes()))
        at = int((starts[name] + 0.3) * rate)
        track[at:at + len(data)] = data[: len(track) - at]
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(track.tobytes())


def subtitles(voices, starts, out: Path):
    def stamp(t: float) -> str:
        ms = int(t * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

    entries, n = [], 0
    for name, text in SCENES:
        parts = [s.strip().rstrip(".") + "." for s in text.split(". ") if s.strip()]
        t = starts[name] + 0.3
        for part in parts:
            d = voices[name][1] * len(part) / sum(map(len, parts))
            n += 1
            shown = part.replace("Aero M R O", "AeroMRO").replace("three D", "3D").replace("Git Hub", "GitHub")
            entries.append(f"{n}\n{stamp(t)} --> {stamp(t + d)}\n{shown}\n")
            t += d
    out.write_text("\n".join(entries), encoding="utf-8")


def main() -> int:
    base, voice, python, ffmpeg, work, out = sys.argv[1:7]
    work, out = Path(work), Path(out)
    (work / "frames").mkdir(parents=True, exist_ok=True)
    voices = narrate(python, voice, work)
    frames: list[tuple[float, Path]] = []
    starts: dict[str, float] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, channel="chromium", args=["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"])
        context = browser.new_context(viewport={"width": W, "height": H})
        context.add_init_script(CURSOR)
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "/?aircraft=model")
        page.wait_for_function("document.documentElement.dataset.aircraft && document.querySelector('.live>span').textContent==='LIVE'", timeout=90000)
        page.wait_for_timeout(2500)
        cdp = context.new_cdp_session(page)

        def on_frame(event):
            path = work / "frames" / f"{len(frames):06}.jpg"
            path.write_bytes(base64.b64decode(event["data"]))
            frames.append((event["metadata"]["timestamp"], path))
            try:
                cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
            except Exception:  # noqa: BLE001 - the page may be navigating
                pass

        cdp.on("Page.screencastFrame", on_frame)
        cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 88, "maxWidth": W, "maxHeight": H})
        stage = Stage(page, base)
        t0 = time.time()
        for name, _ in SCENES:
            begin = time.time()
            starts[name] = begin - t0
            getattr(stage, name)()
            stage.wait(max(0.0, voices[name][1] + 0.9 - (time.time() - begin)))
            print(f"scene {name}: {time.time() - begin:.1f}s")
        total = time.time() - t0
        cdp.send("Page.stopScreencast")
        browser.close()
    print("frames", len(frames), "length", round(total, 1), "page errors", errors)
    lines = []
    for i, (ts, path) in enumerate(frames):
        until = frames[i + 1][0] if i + 1 < len(frames) else t0 + total
        shown_from = t0 if i == 0 else ts
        lines.append(f"file '{path.as_posix()}'\nduration {max(0.001, until - shown_from):.4f}")
    lines.append(f"file '{frames[-1][1].as_posix()}'")
    (work / "frames.txt").write_text("\n".join(lines), encoding="utf-8")
    mix(voices, starts, total, work / "narration.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    subtitles(voices, starts, out.with_suffix(".srt"))
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "frames.txt"), "-i", str(work / "narration.wav"),
                    "-vf", "fps=25,scale=1280:720:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "25",
                    "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100", "-c:a", "aac", "-b:a", "128k", "-t", f"{total:.2f}", "-movflags", "+faststart", str(out)], check=True)
    print(out, f"{out.stat().st_size / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())

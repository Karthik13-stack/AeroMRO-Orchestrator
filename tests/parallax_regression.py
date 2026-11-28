"""Scroll/parallax regression: sample the story page in 5 % scroll steps and compare with a saved baseline.

Usage:
  python tests/parallax_regression.py record  <base_url> tests/baseline/parallax.json
  python tests/parallax_regression.py compare <base_url> tests/baseline/parallax.json

<base_url> must serve the story page WITH media (see tests/README.md). Both runs use fallback fonts (web
fonts are stubbed) so that text metrics, and therefore chapter anchors, are comparable between a build that
loads fonts from Google and one that bundles them.

Tolerances: opacity and video currentTime within 1 % (of 1.0 and of the clip duration); transform strings
must have identical structure, with every number within 1 % or 0.5 px; scroll Y within 1 px.
"""
import json
import re
import sys

from playwright.sync_api import sync_playwright

LAYERS = ["vA", "iA", "pT", "vT", "vB", "iB", "hsw", "hz1", "hz2", "gr", "tint", "desat"]
SAMPLE = """(ids)=>{const g=id=>document.getElementById(id),v=g('vT');
 const L={};for(const id of ids){const s=getComputedStyle(g(id));L[id]={o:+s.opacity,t:s.transform}}
 L.heroCopy={o:1,t:getComputedStyle(document.querySelector('.hero .copy')).transform};
 return {y:scrollY,ct:v.currentTime,dur:v.duration,layers:L,max:document.documentElement.scrollHeight-innerHeight}}"""
NUM = re.compile(r"-?\d+(?:\.\d+)?(?:e-?\d+)?")


def sample(base):
    out = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for tag, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
            c = b.new_context(viewport=vp)
            p = c.new_page()
            p.route(re.compile(r"https://fonts\.(googleapis|gstatic)\.com/.*"),
                    lambda r: r.fulfill(status=200, content_type="text/css", body=""))
            p.route(re.compile(r".*\.woff2?(\?.*)?$"), lambda r: r.fulfill(status=200, content_type="font/woff2", body=b""))
            p.goto(base + "/", wait_until="load")
            p.wait_for_function("document.getElementById('vT').readyState>=1", timeout=20000)
            p.wait_for_timeout(1500)
            total = p.evaluate("document.documentElement.scrollHeight-innerHeight")
            rows = []
            for i in range(21):
                p.evaluate(f"window.scrollTo(0,{total * i / 20})")
                # wait until the smoothed values stop moving
                prev = None
                p.wait_for_timeout(1500)
                for _ in range(40):
                    s = p.evaluate(SAMPLE, LAYERS)
                    key = json.dumps([round(s["ct"], 2), s["layers"]])
                    if key == prev:
                        break
                    prev = key
                    p.wait_for_timeout(300)
                s["pct"] = i * 5
                rows.append(s)
            out[tag] = rows
            c.close()
        b.close()
    return out


def compare(a, b):
    fails, worst = [], {"opacity": 0.0, "time_pct": 0.0, "transform": 0.0, "scrollY": 0.0}
    for tag in a:
        for ra, rb in zip(a[tag], b[tag]):
            where = f"{tag} {ra['pct']:>3}%"
            dy = abs(ra["y"] - rb["y"])
            worst["scrollY"] = max(worst["scrollY"], dy)
            if dy > 1:
                fails.append(f"{where} scrollY {ra['y']} != {rb['y']}")
            dt = abs(ra["ct"] - rb["ct"]) / ra["dur"] * 100
            worst["time_pct"] = max(worst["time_pct"], dt)
            if dt > 1:
                fails.append(f"{where} currentTime {ra['ct']:.3f} != {rb['ct']:.3f}")
            for lid, la in ra["layers"].items():
                lb = rb["layers"][lid]
                do = abs(la["o"] - lb["o"])
                worst["opacity"] = max(worst["opacity"], do)
                if do > 0.01:
                    fails.append(f"{where} {lid} opacity {la['o']} != {lb['o']}")
                if NUM.sub("#", la["t"]) != NUM.sub("#", lb["t"]):
                    fails.append(f"{where} {lid} transform structure {la['t']} != {lb['t']}")
                    continue
                for x, y in zip(map(float, NUM.findall(la["t"])), map(float, NUM.findall(lb["t"]))):
                    d = abs(x - y)
                    worst["transform"] = max(worst["transform"], d)
                    if d > max(0.5, abs(x) * 0.01):
                        fails.append(f"{where} {lid} transform value {x} != {y}")
    return fails, worst


if __name__ == "__main__":
    mode, base, path = sys.argv[1:4]
    now = sample(base)
    if mode == "record":
        with open(path, "w", encoding="utf-8") as f:
            json.dump(now, f, indent=1)
        print(f"baseline written: {path} ({sum(len(v) for v in now.values())} samples)")
        sys.exit(0)
    with open(path, encoding="utf-8") as f:
        base_data = json.load(f)
    fails, worst = compare(base_data, now)
    print("step   scrollY(base/now)   currentTime(base/now)   vT/vA/tint opacity (base | now)")
    for tag in base_data:
        print(f"-- {tag}")
        for a, b in zip(base_data[tag], now[tag]):
            op = lambda r: "/".join(f"{r['layers'][k]['o']:.2f}" for k in ("vT", "vA", "tint"))  # noqa: E731
            print(f"{a['pct']:>3}%  {a['y']:>8.0f}/{b['y']:<8.0f}  {a['ct']:6.3f}/{b['ct']:<6.3f}   {op(a)} | {op(b)}")
    print("largest differences:", {k: round(v, 5) for k, v in worst.items()})
    print(f"{len(fails)} difference(s) beyond tolerance")
    for f_ in fails[:40]:
        print("  FAIL", f_)
    sys.exit(1 if fails else 0)

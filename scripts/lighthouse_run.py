"""Lighthouse pass against the live story page (mobile + desktop presets). Needs Node and the Playwright Chromium.

    python scripts/lighthouse_run.py
Writes docs/lighthouse-<preset>.json and prints the headline numbers. Lighthouse is downloaded by npx on first use.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from browser_common import ROOT, server


def chromium() -> str:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "ms-playwright"
    for pat in ("chromium-*/chrome-win64/chrome.exe", "chromium-*/chrome-win/chrome.exe", "chromium-*/chrome-linux/chrome", "chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium"):
        hits = sorted(base.glob(pat))
        if hits:
            return str(hits[-1])
    raise SystemExit("Playwright Chromium not found; run: python -m playwright install chromium")


def main() -> int:
    chrome = chromium()
    npx = "npx.cmd" if sys.platform == "win32" else "npx"
    out: dict = {}
    with server(interval="0.5") as (base, _):
        for preset in ("desktop", "mobile"):
            path = ROOT / "docs" / f"lighthouse-{preset}.json"
            cmd = [npx, "--yes", "lighthouse@12", f"{base}/", "--chrome-path", chrome, "--chrome-flags=--headless=new --no-sandbox --use-gl=swiftshader",
                   "--only-categories=performance,accessibility,best-practices", "--output=json", f"--output-path={path}", "--quiet"]
            if preset == "desktop":
                cmd.append("--preset=desktop")
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
            if r.returncode != 0 or not path.exists():
                print(f"{preset}: lighthouse failed\n{r.stderr[-800:]}")
                return 1
            j = json.loads(path.read_text(encoding="utf-8"))
            a = j["audits"]
            out[preset] = {"performance": round(j["categories"]["performance"]["score"] * 100), "accessibility": round(j["categories"]["accessibility"]["score"] * 100),
                           "best_practices": round(j["categories"]["best-practices"]["score"] * 100),
                           "LCP_s": round(a["largest-contentful-paint"]["numericValue"] / 1000, 2), "CLS": round(a["cumulative-layout-shift"]["numericValue"], 3),
                           "TBT_ms": round(a["total-blocking-time"]["numericValue"]), "FCP_s": round(a["first-contentful-paint"]["numericValue"] / 1000, 2)}
            failed = [(k, v["title"]) for k, v in a.items() if v.get("score") == 0 and v.get("scoreDisplayMode") == "binary"]
            out[preset]["failed_audits"] = failed[:12]
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

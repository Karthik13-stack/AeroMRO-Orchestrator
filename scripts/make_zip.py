"""Build AeroMRO-Orchestrator.zip (reproducible: sorted entries, fixed timestamps).

Excludes: .venv, node_modules, __pycache__, data, frontend/dist, weights, .env, *.pyc, *.db, *.sqlite, *.log, caches,
raw reference media (only STYLE_BRIEF.md and LICENSES.md are kept from reference/). Everything is placed under a top-level
AeroMRO-Orchestrator/ folder. Windows scripts (.bat, .ps1) are written with CRLF line endings.

    python scripts/make_zip.py [output.zip]
"""
from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "AeroMRO-Orchestrator"
EXCLUDE_DIRS = {".venv", "node_modules", "__pycache__", "data", "dist", "weights", ".pytest_cache", ".git", ".vite", ".mypy_cache", "mutation_backups", "backups", "test-results"}
EXCLUDE_SUFFIX = {".pyc", ".db", ".sqlite", ".log", ".pt"}
EXCLUDE_NAMES = {".env", "AeroMRO-Orchestrator.zip", "Thumbs.db", ".DS_Store"}
REFERENCE_KEEP = {"STYLE_BRIEF.md", "LICENSES.md"}
EXCLUDE_GLOBS = ["docs/lighthouse-*.json", "docs/screens/*-scene-*", "docs/screens/*reduced-motion-compliance*",
                 "docs/screens/story-offline-reduced-motion-top.png",  # screenshots of the replaced story page
                 # files of the replaced UI and one-off helpers, kept on disk but not shipped
                 "frontend/src/story/*", "frontend/src/story/*/*", "frontend/src/console/*", "frontend/src/App.tsx", "frontend/src/main.tsx",
                 "frontend/src/lib/mockData.ts", "frontend/src/design-tokens.css", "frontend/src/fonts-story.css",
                 "frontend/scripts/copy-story-page.mjs", "scripts/story_shots.py", "test_server.py", "verify-console.js",
                 "tests/baseline/screens/*", "tests/baseline/chapters/*.png", "docs/screens/story-offline-*",  # large images
                 "docs/screens/story-live-mobile-0[134679]*", "docs/screens/story-live-desktop-0[1469]*"]  # raw reports are large; the headline numbers are in VERIFICATION.md
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
CR, LF = b"\r", b"\n"


def included(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    parts = rel.parts
    if any(p in EXCLUDE_DIRS for p in parts[:-1]):
        return False
    if parts[:3] == ("frontend", "public", "media"):  # generated from ./reference by scripts/media.mjs
        return False
    if path.name.startswith("C") and "AppData" in path.name:  # stray log file with a mangled Windows path as its name
        return False
    if parts[0].startswith("data-old"):  # earlier databases kept aside by a reset
        return False
    if path.name in EXCLUDE_NAMES or path.suffix in EXCLUDE_SUFFIX:
        return False
    if parts[0] == "reference" and path.name not in REFERENCE_KEEP:
        return False
    if any(rel.match(g) for g in EXCLUDE_GLOBS):
        return False
    return True


def payload(p: Path) -> bytes:
    data = p.read_bytes()
    if p.suffix in (".bat", ".ps1"):  # cmd.exe can misparse LF-only batch files
        data = data.replace(CR + LF, LF).replace(LF, CR + LF)
    return data


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "AeroMRO-Orchestrator.zip"
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and included(p))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            info = zipfile.ZipInfo(f"{TOP}/{p.relative_to(ROOT).as_posix()}", FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if p.suffix == ".sh" else 0o644) << 16
            z.writestr(info, payload(p))
    print(f"{out}  {len(files)} files  {out.stat().st_size / 1024:.0f} KiB  sha256={hashlib.sha256(out.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Fault to signed ticket: scroll story page ("/")

Single-file page (`index.html`, no build needed to preview). Real footage is optional and auto-loads after one build step.

## Preview now
Open `index.html` through any static server (`node scripts/serve.mjs . 8080`). With no media it shows the drawn 3D aircraft and sky.
Add `?dev` to the URL to show the media loader and the wing-marker helper.

## Use real footage (realistic aircraft and background)
1. Put clips in `reference/` named `runway.mp4` (idle hero loop) and `takeoff.mp4` (scrubbed by scroll). Optional: `night.*`, `aircraft.png` (transparent).
2. Fill in every TODO row in `reference/LICENSES.md` (author, source URL, licence, date). Do not ship clips without it.
3. Run `node scripts/build-media.mjs --out public/media --inject index.html` (needs ffmpeg). It writes 1080p/720p MP4, 720p WebM, WebP posters and the manifest, and fails if any file is over 10 MB.
4. Serve with HTTP Range support (`scripts/serve.mjs`, Vite and FastAPI StaticFiles all work), otherwise scrubbing stalls.
Raw files in `reference/` must not go in the release zip.

## Swap the hero video / change the palette
- Hero video: replace `reference/runway.mp4` and re-run step 3.
- Palette: edit the CSS variables at the top of `index.html` (`--navy`, `--cyan`, `--amber`, `--rose`, `--ink`, `--glass`).
- Framing: `REAL_CFG.hero.focusY` (0-100) in the real-footage script block.
- Spar glow: `REAL_CFG.hotspot` ({enabled, intensity, pulse, path:[{t,x,y,size}]}). Use `?dev` > "Mark wing" to record the path.

## Tests (need Playwright + Chromium)
`python tests/footage_test.py <url_with_media> <url_empty>` and `python tests/chapter_shots.py <url> <out_dir>`.

## Known limits
Verified only with stand-in clips, not real footage. Scroll smoothness was not under 50 ms for every frame in a no-GPU browser. Night crossfade, aircraft cutout, iOS Safari and Lighthouse were not run. Fonts load from Google Fonts here; bundle them for the offline build.

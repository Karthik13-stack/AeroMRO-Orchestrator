# Scroll tests

`baseline/` was recorded from the untouched `frontend-final.zip` page with synthetic stand-in clips
(runway 4 s, takeoff 8 s, generated with ffmpeg test patterns). To compare: copy `frontend/dist` elsewhere,
add the same kind of clips and `manifest.json` under `media/`, run `node frontend/scripts/inject-manifest.mjs <copy>`,
serve it, then `python tests/parallax_regression.py compare <url> tests/baseline/parallax.json`.

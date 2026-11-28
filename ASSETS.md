# Assets

Project author: G Sai Mani Karthik

> All data, regulations, manuals and parts shown in this project are **synthetic**. Not flight-certified; advisory only.

**Shipped media:** one third-party 3D model and two third-party sky photographs (each in two sizes). No video.

Sky: [Qwantani Sunset](https://polyhaven.com/a/qwantani_sunset_puresky) and [Qwantani Moonrise](https://polyhaven.com/a/qwantani_moonrise_puresky) (Pure Sky) by Greg Zaal and Jarod Guest, Poly Haven, [CC0](https://polyhaven.com/license), retrieved 2026-11-28. Tonemapped JPGs cropped to the upper 56 % and resized to WebP (`frontend/public/sky/`).

| Asset | What it is | Source | Licence |
|---|---|---|---|
| Story sky, mountains, clouds, fallback aircraft | Raymarched WebGL shader inside `frontend/index.html` | Supplied with `frontend-final.zip` | Project owner's |
| Story airliner `models/airliner-high.glb` (1.6 MB, about 141k triangles), `airliner-low.glb` (0.9 MB, about 47k) | ["Airbus A320"](https://sketchfab.com/3d-models/airbus-a320-d3b0dc06ae174031b87403144b15de61) by Blender Studio, retrieved 2026-11-28. Changes: airline name and logos removed, glazing made opaque, simplified, meshopt-compressed (`scripts/optimize_model.mjs`) | Blender Studio | CC BY 4.0, credited on the story page. The licence covers the model; "Airbus" and "A320" are the manufacturer's marks and no affiliation is implied |
| Console sensor map | Procedural geometry (`AircraftViewer.tsx`) | Original | Same as project |
| Chakra Petch, Instrument Sans, JetBrains Mono | `@fontsource` packages, bundled | Respective font authors | SIL Open Font License 1.1 |
| Screenshots in `docs/screens/` | Captured from this app by `scripts/story_e2e.py` and `scripts/ui_e2e.py` | Generated | Same as project |

## Demonstration video

`docs/demo/AeroMRO-demo.mp4` was recorded from this app by `scripts/demo_video.py`. Narration uses the [Piper](https://github.com/OHF-Voice/piper1-gpl) voice `en_US-ljspeech-high`, trained on the public-domain [LJ Speech](https://keithito.com/LJ-Speech-Dataset/) dataset.

## Design method credit

The colour and interface clean-up followed [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky ([@heydamir](https://x.com/heydamir)), licensed CC BY 4.0. Only its written guidance was used (commit `620163e`); none of its code or images ship with this project.

## Libraries bundled at build time (no CDN at run time)

React, React DOM, React Router, Plotly.js basic bundle, Three.js, @react-three/fiber (all MIT). The story page itself uses no library.

## Optional footage

Not shipped. See README "Swap the hero video / change the palette". The optimisation step has not been run with real clips (no ffmpeg on the build machine).

# Reference media licences

Every file that ships in the build needs a completed row here. Raw files in this folder are NOT shipped
(exclude `reference/` from the release zip; `scripts/build-media.mjs` writes optimised copies to `public/media/`).

Auto-loaded names: `takeoff.<video>`, `runway.<video>`, `night.<video|image>` (optional), `day.<video|image>` (optional), `aircraft.png` (optional).

| Slot | File | Title | Author / creator | Source URL | Licence (name + URL) | Date retrieved | Ships? |
|---|---|---|---|---|---|---|---|
| Takeoff (scrubbed) | takeoff.mp4 | TODO: title from the source page | TODO | TODO | TODO | TODO YYYY-MM-DD | not until filled in |
| Runway (idle loop) | runway.mp4 | TODO: title from the source page | TODO | TODO | TODO | TODO YYYY-MM-DD | not until filled in |
| Night sky | night.* | (not supplied) | | | | | |
| Aircraft cutout | aircraft.png | (not supplied) | | | | | |
| Sky, golden hour (cropped, resized) | sky/sunset-4k.webp, sky/sunset-2k.webp | Qwantani Sunset (Pure Sky) | Greg Zaal, Jarod Guest | https://polyhaven.com/a/qwantani_sunset_puresky | CC0, https://polyhaven.com/license | 2026-11-28 | yes |
| Sky, night (cropped, resized) | sky/moonrise-4k.webp, sky/moonrise-2k.webp | Qwantani Moonrise (Pure Sky) | Greg Zaal, Jarod Guest | https://polyhaven.com/a/qwantani_moonrise_puresky | CC0, https://polyhaven.com/license | 2026-11-28 | yes |
| 3D aircraft (modified: livery and logos removed, simplified, compressed) | models/airliner-high.glb, models/airliner-low.glb | Airbus A320 | Blender Studio | https://sketchfab.com/3d-models/airbus-a320-d3b0dc06ae174031b87403144b15de61 | CC BY 4.0, http://creativecommons.org/licenses/by/4.0/ | 2026-11-28 | yes |

## Visible trademarks and liveries
Both clips show real airline aircraft (EVA Air and FedEx liveries). Airline names, logos and liveries are trademarks of their owners.
- A stock licence normally covers the footage, not the trademarks in it. Check the licence text for editorial-only or "no commercial use of trademarks" limits.
- Page copy must not state or imply any affiliation with, endorsement by, or data from these airlines. The shipped copy names no airline.
- If the licence does not allow this use, replace the clip or blur/crop the livery before release.

## Checks before release
- [ ] The TODO cells above are filled in from each clip's own page (not the site homepage).
- [ ] The licence allows web use in a product, and attribution is added to the page/README if it requires it.
- [ ] Every optimised output is under 10 MB (the build fails otherwise); `reference/` is excluded from the zip.

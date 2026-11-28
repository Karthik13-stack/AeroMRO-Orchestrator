# Style brief: "golden hour to HUD night"

> The product shows synthetic data only and is not flight-certified; the visual language below does not imply certification or real data.

## Honest provenance

**No reference files were present in `./reference/` when this was built**, and neither `ffmpeg` nor `ffprobe` was available, so nothing could be probed, contact-sheeted or colour-sampled. This brief is therefore derived from the *textual description* of the three references, not from the footage. If you add real reference files, re-run the inspection (`ffprobe` each file, extract a contact sheet with `ffmpeg`, sample the palette) and update the "sampled" rows below.

## What was borrowed from each described reference

| Reference (as described) | Borrowed |
|---|---|
| Clip 1: pilot with goggles and oxygen mask over snowy mountains at sunset | Warm golden-hour mood: amber to rose to deep navy sky; layered snow-lit ridges with a thin pale rim light; haze at the foreground. Implemented as procedural SVG ridges (`snow` outline), cloud layers and a sun glow. |
| Clip 2: spaceship cockpit with circular radar HUD displays and a galaxy beyond the canopy | Night-cockpit language: near-black navy, cyan hairline strokes, radar rings with tick marks and a sweep, glass panels with corner brackets, monospace numerals, a starfield. Implemented in the console and the sign-off scene. |
| Clip 3: tutorial on layered parallax scrolling (technique only) | Independent layer speeds via `transform: translate3d` only (never `top`/`left`/margin), GSAP ScrollTrigger scrub, Lenis smooth scroll, pinned scenes. |

## Palette (tokens in `frontend/src/styles.css`)

Chosen to evoke the descriptions; contrast pairs checked against WCAG AA.

| Token | Value | Use |
|---|---|---|
| `--bg-0` / `--bg-1` | `#060d1a` / `#0b1730` | night ground, panels |
| `--cyan` | `#32d4e8` | HUD strokes, interaction |
| `--text` / `--muted` | `#e8f0fa` / `#a3b5ce` | text (muted is 8.2:1 on `--bg-1`) |
| `--caution` / `--warning` / `--advisory` | `#f0a81a` / `#ff6a60` / `#35c1d6` | cockpit-alert severities |
| `--sun-1/2/3`, `--dusk` | `#ffb347` `#e8667d` `#7a4a8c` `#1b2a52` | sunset sky and ridges |

## Type

One display face (Barlow Semi Condensed, 600/700), one text face (Source Serif 4, used for quoted regulatory text), and a monospace face (JetBrains Mono) for numbers, hashes and data. Fonts are bundled, so the app works offline.

## Motion character

Slow, weighty, scroll-scrubbed (no autoplay loops): layers drift at 0.08x to 1.15x; the colour shift from day to night is a single opacity cross-fade across the whole story; the 3D camera is a smoothed path keyed to scroll progress. **The console and the signing screen are deliberately calm**: no parallax, no decorative motion, only small status feedback. `prefers-reduced-motion` removes all scroll animation and shows a static stacked layout with identical content.

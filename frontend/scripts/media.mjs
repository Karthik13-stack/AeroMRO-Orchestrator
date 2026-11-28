#!/usr/bin/env node
// prebuild: optimise ./reference media into public/media, shipping ONLY files with a completed licence row.
// An empty ./reference/ produces an empty manifest and needs no ffmpeg.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const ref = path.resolve(here, "../../reference");
const out = path.resolve(here, "../public/media");
const licences = path.join(ref, "LICENSES.md");

const rows = fs.existsSync(licences)
  ? fs.readFileSync(licences, "utf8").split(/\r?\n/).filter((l) => l.startsWith("|")).map((l) => l.split("|").slice(1, -1).map((c) => c.trim()))
  : [];
// columns: Slot | File | Title | Author | Source URL | Licence | Date | Ships?
const licensed = (file) => {
  const slot = file.replace(/\.[^.]+$/, "").toLowerCase();
  return rows.some((r) => r.length >= 8 && [file.toLowerCase(), `${slot}.*`].includes(r[1].toLowerCase())
    && r.slice(2, 7).every((c) => c && !/todo/i.test(c)) && !/^(no|not)\b/i.test(r[7]));
};

const SLOT = /^(takeoff|runway|day|night)\.(mp4|mov|m4v|webm|mkv|jpe?g|png|webp|avif)$|^aircraft\.(png|webp)$/i;
const candidates = fs.existsSync(ref) ? fs.readdirSync(ref).filter((f) => SLOT.test(f)) : [];
const staging = fs.mkdtempSync(path.join(os.tmpdir(), "aeromro-ref-"));
for (const file of candidates) {
  if (licensed(file)) fs.copyFileSync(path.join(ref, file), path.join(staging, file));
  else console.warn(`media: SKIPPED ${file}: no completed row in reference/LICENSES.md`);
}

// public/media is generated output: drop earlier results so nothing stale is shipped
fs.mkdirSync(out, { recursive: true });
for (const f of fs.readdirSync(out)) if (/\.(mp4|webm|webp|avif|jpg|png|json)$/i.test(f)) fs.unlinkSync(path.join(out, f));

const r = spawnSync(process.execPath, [path.join(here, "build-media.mjs"), "--ref", staging, "--out", out], { stdio: "inherit" });
for (const f of fs.readdirSync(staging)) fs.unlinkSync(path.join(staging, f));
fs.rmdirSync(staging);
process.exit(r.status ?? 1);

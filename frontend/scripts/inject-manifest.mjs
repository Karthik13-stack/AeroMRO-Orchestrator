#!/usr/bin/env node
// postbuild: write the media manifest into the built story page.  Usage: node scripts/inject-manifest.mjs [dist]
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const dist = path.resolve(process.argv[2] ?? path.join(path.dirname(fileURLToPath(import.meta.url)), "../dist"));
const manifest = path.join(dist, "media/manifest.json");
const page = path.join(dist, "index.html");
const json = fs.existsSync(manifest) ? JSON.stringify(JSON.parse(fs.readFileSync(manifest, "utf8"))) : "{}";
const re = /(<script id="media-manifest" type="application\/json">)[\s\S]*?(<\/script>)/;
const html = fs.readFileSync(page, "utf8");
if (!re.test(html)) {
  console.error(`inject-manifest: media-manifest tag not found in ${page}`);
  process.exit(1);
}
fs.writeFileSync(page, html.replace(re, (_m, open, close) => open + json.replace(/</g, "\\u003c") + close));
console.log(`inject-manifest: ${json === "{}" ? "no media (drawn scene)" : "media manifest injected"}`);

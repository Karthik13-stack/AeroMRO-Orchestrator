/** RFC 8785-style canonical JSON (matches backend core/canonical.py) and the evidence digest. */
import type { Evidence } from "./types";

export function canonical(value: unknown): string {
  if (value === null) return "null";
  switch (typeof value) {
    case "boolean": return value ? "true" : "false";
    case "number":
      if (!Number.isFinite(value)) throw new Error("NaN/Infinity cannot be canonicalised");
      return JSON.stringify(value); // ES6 number formatting, as RFC 8785 requires
    case "string": return JSON.stringify(value);
    case "object": {
      if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
      const obj = value as Record<string, unknown>;
      const keys = Object.keys(obj).sort(); // default sort compares UTF-16 code units
      return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical(obj[k])}`).join(",")}}`;
    }
    default: throw new Error(`cannot canonicalise ${typeof value}`);
  }
}

export async function sha256Hex(text: string): Promise<string> {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  return Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("");
}

/** Recompute the digest the backend bound into the proposal: sha256(canonical({anomaly, twin, citations, logistics, reasoning_head})). */
export async function evidenceDigest(ev: Evidence): Promise<string> {
  return sha256Hex(canonical({ anomaly: ev.anomaly, twin: ev.twin, citations: ev.citations, logistics: ev.logistics, reasoning_head: ev.reasoning.head_hash }));
}

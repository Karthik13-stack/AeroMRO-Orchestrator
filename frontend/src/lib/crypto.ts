/**
 * Browser-side signing with WebCrypto (ECDSA P-256 / SHA-256).
 * DEMO STAND-IN for a hardware token / WebAuthn / HSM (see PRODUCTION_HARDENING.md).
 * The private key is generated NON-EXTRACTABLE; signatures are IEEE-P1363 r||s (64 bytes), base64.
 */
import type { Decision } from "./types";

const HEX64 = /^[0-9a-f]{64}$/;

export function signingMessage(decision: Decision, hash: string): string {
  if (!HEX64.test(hash)) throw new Error("refusing to sign: payload hash must be 64 lowercase hex characters");
  return `AEROMRO-v1|${decision}|${hash}`;
}

export function secureContextProblem(): string | null {
  if (typeof crypto === "undefined" || !crypto.subtle) {
    return "Signing needs WebCrypto, which browsers only provide on secure origins. Open this app via http://localhost:8000 (or 127.0.0.1) or over HTTPS.";
  }
  return null;
}

export const b64 = (buf: ArrayBuffer | Uint8Array): string => {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s);
};

export async function generateKeyPair(): Promise<CryptoKeyPair> {
  return crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, false, ["sign", "verify"]) as Promise<CryptoKeyPair>;
}

export async function exportSpki(publicKey: CryptoKey): Promise<string> {
  return b64(await crypto.subtle.exportKey("spki", publicKey));
}

export async function fingerprint(spkiB64: string): Promise<string> {
  const raw = Uint8Array.from(atob(spkiB64), (c) => c.charCodeAt(0));
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", raw));
  return Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("").slice(0, 16);
}

/** Signs the LOCALLY computed message (never a server-supplied string). */
export async function signDecision(privateKey: CryptoKey, decision: Decision, hash: string): Promise<string> {
  const msg = new TextEncoder().encode(signingMessage(decision, hash));
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, privateKey, msg);
  return b64(sig);
}

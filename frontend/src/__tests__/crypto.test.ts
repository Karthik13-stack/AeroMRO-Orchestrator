import { describe, expect, it } from "vitest";
import { exportSpki, fingerprint, generateKeyPair, signDecision, signingMessage } from "../lib/crypto";
import { keystore } from "../lib/keystore";

const HASH = "a".repeat(64);

describe("WebCrypto signing", () => {
  it("builds the exact message the server verifies", () => {
    expect(signingMessage("APPROVE", HASH)).toBe(`AEROMRO-v1|APPROVE|${HASH}`);
  });

  it("refuses to sign anything that is not 64 lowercase hex characters", async () => {
    const pair = await generateKeyPair();
    for (const bad of ["", "xyz", "A".repeat(64), "a".repeat(63), `${"a".repeat(64)}\n`, "../etc/passwd"]) {
      await expect(signDecision(pair.privateKey, "APPROVE", bad)).rejects.toThrow(/64 lowercase hex/);
    }
  });

  it("generates a NON-extractable private key", async () => {
    const pair = await generateKeyPair();
    expect(pair.privateKey.extractable).toBe(false);
    await expect(crypto.subtle.exportKey("pkcs8", pair.privateKey)).rejects.toBeTruthy();
  });

  it("produces a 64-byte IEEE-P1363 signature that verifies over the local message", async () => {
    const pair = await generateKeyPair();
    const sig = Uint8Array.from(atob(await signDecision(pair.privateKey, "APPROVE", HASH)), (c) => c.charCodeAt(0));
    expect(sig.length).toBe(64);
    const ok = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, pair.publicKey, sig, new TextEncoder().encode(signingMessage("APPROVE", HASH)));
    expect(ok).toBe(true);
    const wrongDecision = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, pair.publicKey, sig, new TextEncoder().encode(signingMessage("REJECT", HASH)));
    expect(wrongDecision).toBe(false); // the decision is bound into the signature
  });

  it("fingerprints the SPKI as 16 hex chars", async () => {
    const pair = await generateKeyPair();
    const fp = await fingerprint(await exportSpki(pair.publicKey));
    expect(fp).toMatch(/^[0-9a-f]{16}$/);
  });
});

describe("IndexedDB key store", () => {
  it("round-trips a non-extractable key pair and still signs with the restored key", async () => {
    const pair = await generateKeyPair();
    const spki = await exportSpki(pair.publicKey);
    await keystore.put({ engineer_id: "ENG-T", privateKey: pair.privateKey, publicKey: pair.publicKey, spki, created: "now" });
    const back = await keystore.get("ENG-T");
    expect(back?.spki).toBe(spki);
    expect(back?.privateKey.extractable).toBe(false);
    const sig = await signDecision(back!.privateKey, "REJECT", HASH);
    expect(sig.length).toBeGreaterThan(80);
    await keystore.delete("ENG-T");
    expect(await keystore.get("ENG-T")).toBeUndefined();
  });
});

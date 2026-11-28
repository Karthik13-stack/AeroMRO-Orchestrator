import { useCallback, useEffect, useState } from "react";
import { api } from "../../lib/api";
import { exportSpki, fingerprint, generateKeyPair, secureContextProblem } from "../../lib/crypto";
import { keystore, type StoredKey } from "../../lib/keystore";
import type { Engineer } from "../../lib/types";

export interface SigningKey {
  stored: StoredKey | null;
  localFingerprint: string | null;
  serverFingerprint: string;
  mismatch: boolean;       // the key in this browser differs from the one registered on the server
  unregistered: boolean;   // this browser has a key but the server has none registered for the engineer
  problem: string | null;
  busy: boolean;
  error: string | null;
  create: () => Promise<void>;
}

/** Per-engineer demo key in IndexedDB. STAND-IN for a hardware token / WebAuthn / HSM. */
export function useSigningKey(engineer: Engineer | undefined, onEnrolled: () => void): SigningKey {
  const [stored, setStored] = useState<StoredKey | null>(null);
  const [fp, setFp] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const problem = secureContextProblem();
  const id = engineer?.engineer_id;

  useEffect(() => {
    let alive = true;
    setStored(null);
    setFp(null);
    if (!id || problem) return;
    keystore.get(id).then(async (k) => {
      if (!alive) return;
      setStored(k ?? null);
      setFp(k ? await fingerprint(k.spki) : null);
    }).catch((e) => alive && setError(`Key store unavailable: ${e instanceof Error ? e.message : e}`));
    return () => { alive = false; };
  }, [id, problem]);

  const create = useCallback(async () => {
    if (!id) return;
    setBusy(true);
    setError(null);
    try {
      const pair = await generateKeyPair();
      const spki = await exportSpki(pair.publicKey);
      const rec: StoredKey = { engineer_id: id, privateKey: pair.privateKey, publicKey: pair.publicKey, spki, created: new Date().toISOString() };
      await keystore.put(rec);
      await api.enrollKey(id, spki);
      setStored(rec);
      setFp(await fingerprint(spki));
      onEnrolled();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [id, onEnrolled]);

  const serverFingerprint = engineer?.key_fingerprint ?? "";
  return { stored, localFingerprint: fp, serverFingerprint, mismatch: !!stored && !!serverFingerprint && fp !== serverFingerprint,
    unregistered: !!stored && !serverFingerprint && !!engineer, problem, busy, error, create };
}

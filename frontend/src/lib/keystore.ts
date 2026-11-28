/** IndexedDB key store: one non-extractable key pair per engineer (demo stand-in for a hardware token). */
export interface StoredKey {
  engineer_id: string;
  privateKey: CryptoKey;
  publicKey: CryptoKey;
  spki: string;
  created: string;
}

const DB = "aeromro-demo-keys";
const STORE = "keys";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "engineer_id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const t = db.transaction(STORE, mode);
        const r = fn(t.objectStore(STORE));
        t.oncomplete = () => {
          db.close();
          resolve(r.result);
        };
        t.onerror = () => reject(t.error);
        t.onabort = () => reject(t.error);
      }),
  );
}

export const keystore = {
  get: (engineerId: string) => tx<StoredKey | undefined>("readonly", (s) => s.get(engineerId)),
  put: (k: StoredKey) => tx("readwrite", (s) => s.put(k)),
  delete: (engineerId: string) => tx("readwrite", (s) => s.delete(engineerId)),
};

// Node WebCrypto signer used by smoke_e2e.py --webcrypto: the SAME API the browser uses (crypto.subtle, ECDSA P-256).
//   node webcrypto_sign.mjs keygen <keyfile>                     -> prints the SPKI public key (base64)
//   node webcrypto_sign.mjs sign <keyfile> <DECISION> <hash>     -> prints the IEEE-P1363 signature (base64)
import { webcrypto } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";

const subtle = webcrypto.subtle;
const [cmd, keyfile, decision, hash] = process.argv.slice(2);

if (cmd === "keygen") {
  const pair = await subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  writeFileSync(keyfile, JSON.stringify(await subtle.exportKey("jwk", pair.privateKey)));
  console.log(Buffer.from(await subtle.exportKey("spki", pair.publicKey)).toString("base64"));
} else if (cmd === "sign") {
  if (!/^[0-9a-f]{64}$/.test(hash ?? "")) { console.error("hash must be 64 lowercase hex characters"); process.exit(2); }
  const key = await subtle.importKey("jwk", JSON.parse(readFileSync(keyfile, "utf8")), { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const msg = new TextEncoder().encode(`AEROMRO-v1|${decision}|${hash}`);
  console.log(Buffer.from(await subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, msg)).toString("base64"));
} else {
  console.error("usage: keygen <keyfile> | sign <keyfile> <DECISION> <hash>");
  process.exit(2);
}

"""Decision signing: ECDSA P-256 / SHA-256 over "AEROMRO-v1|<DECISION>|<proposal_hash>".

Deliberate tightening vs. "sign the hash": the decision is inside the signed
message, so an APPROVE signature cannot be replayed as a REJECT.

Public key = SPKI DER (base64). Signature = IEEE-P1363 r||s (64 bytes, base64),
exactly what browser WebCrypto emits for ECDSA P-256.
"""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import date

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature

from .errors import SignatureRejected
from .schemas import Engineer, SignedDecision, WorkPackageProposal

PREFIX = "AEROMRO-v1"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def signing_message(decision: str, proposal_hash: str) -> bytes:
    if not _HEX64.match(proposal_hash):
        raise ValueError("proposal hash must be 64 lowercase hex characters")
    return f"{PREFIX}|{decision}|{proposal_hash}".encode("ascii")


def key_fingerprint(public_key_b64: str) -> str:
    """First 16 hex chars of SHA-256(SPKI); empty string when there is no key."""
    if not public_key_b64:
        return ""
    try:
        der = base64.b64decode(public_key_b64, validate=True)
    except Exception:
        return ""
    return hashlib.sha256(der).hexdigest()[:16]


def generate_keypair() -> tuple[ec.EllipticCurvePrivateKey, str]:
    """Test/demo helper: returns (private key, SPKI base64)."""
    priv = ec.generate_private_key(ec.SECP256R1())
    spki = priv.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return priv, base64.b64encode(spki).decode()


def sign_decision(priv: ec.EllipticCurvePrivateKey, decision: str, proposal_hash: str) -> str:
    """Produce a P1363 base64 signature (what the browser does)."""
    der = priv.sign(signing_message(decision, proposal_hash), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    return base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()


def verify_signature(public_key_b64: str, decision: str, proposal_hash: str, signature_b64: str) -> bool:
    """Pure cryptographic check. Raises ValueError for unparsable key; False for a bad signature."""
    try:
        pub = serialization.load_der_public_key(base64.b64decode(public_key_b64, validate=True))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"unparsable public key: {exc}") from exc
    if not isinstance(pub, ec.EllipticCurvePublicKey) or not isinstance(pub.curve, ec.SECP256R1):
        raise ValueError("public key is not ECDSA P-256")
    try:
        raw = base64.b64decode(signature_b64, validate=True)
    except Exception:
        return False
    if len(raw) != 64:
        return False
    r, s = int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
    try:
        pub.verify(encode_dss_signature(r, s), signing_message(decision, proposal_hash), ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def verify_signed_decision(
    engineer: Engineer | None,
    decision: SignedDecision,
    proposal: WorkPackageProposal,
    today: date | None = None,
) -> None:
    """Raise SignatureRejected(code) unless every check passes. Checks run in this order."""
    today = today or date.today()
    if engineer is None:
        raise SignatureRejected("UNKNOWN_ENGINEER", f"no engineer {decision.engineer_id!r}")
    if engineer.role != "CERTIFYING_ENGINEER":
        raise SignatureRejected("ROLE_NOT_PERMITTED", f"{engineer.engineer_id} has role {engineer.role}")
    if engineer.license_expires < today:
        raise SignatureRejected("LICENSE_EXPIRED", f"license expired on {engineer.license_expires}")
    if engineer.key_revoked or not engineer.public_key or (engineer.key_expires and engineer.key_expires < today):
        raise SignatureRejected("KEY_INVALID", "signing key is missing, revoked or expired")
    recomputed = proposal.compute_hash()
    if decision.proposal_id != proposal.proposal_id or decision.payload_hash != recomputed:
        raise SignatureRejected("HASH_MISMATCH", "signed hash does not match the current proposal")
    try:
        ok = verify_signature(engineer.public_key, decision.decision, recomputed, decision.signature)
    except ValueError as exc:
        raise SignatureRejected("KEY_INVALID", str(exc)) from exc
    if not ok:
        raise SignatureRejected("BAD_SIGNATURE", "signature does not verify against the registered key")

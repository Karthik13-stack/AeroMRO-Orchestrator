from datetime import date, timedelta

import pytest

from app.core.errors import SignatureRejected
from app.core.schemas import Engineer, SignedDecision
from app.core.signing import generate_keypair, sign_decision, signing_message, verify_signature, verify_signed_decision
from tests.factories import make_proposal

TODAY = date(2026, 6, 1)


def _eng(pub, **kw):
    base = dict(engineer_id="ENG-001", name="A", role="CERTIFYING_ENGINEER", license_expires=TODAY + timedelta(days=100), public_key=pub)
    base.update(kw)
    return Engineer(**base)


def _dec(priv, p, decision="APPROVE", **kw):
    h = p.compute_hash()
    base = dict(proposal_id=p.proposal_id, engineer_id="ENG-001", decision=decision, payload_hash=h,
                signature=sign_decision(priv, decision, h))
    base.update(kw)
    return SignedDecision(**base)


def code_of(eng, dec, p):
    with pytest.raises(SignatureRejected) as ei:
        verify_signed_decision(eng, dec, p, TODAY)
    return ei.value.code


def test_valid_signature_passes():
    priv, pub = generate_keypair()
    p = make_proposal()
    verify_signed_decision(_eng(pub), _dec(priv, p), p, TODAY)


def test_message_format():
    assert signing_message("APPROVE", "a" * 64) == b"AEROMRO-v1|APPROVE|" + b"a" * 64
    with pytest.raises(ValueError):
        signing_message("APPROVE", "xyz")


def test_tampered_payload_fails_hash_mismatch():
    priv, pub = generate_keypair()
    p = make_proposal()
    d = _dec(priv, p)
    edited = p.model_copy(update={"rationale": "edited after signing"})
    assert code_of(_eng(pub), d, edited) == "HASH_MISMATCH"


def test_wrong_key_bad_signature():
    priv, _ = generate_keypair()
    _, other_pub = generate_keypair()
    p = make_proposal()
    assert code_of(_eng(other_pub), _dec(priv, p), p) == "BAD_SIGNATURE"


def test_decision_bound_into_signature():
    priv, pub = generate_keypair()
    p = make_proposal()
    approve = _dec(priv, p, "APPROVE")
    replay = approve.model_copy(update={"decision": "REJECT"})
    assert code_of(_eng(pub), replay, p) == "BAD_SIGNATURE"


def test_expired_license():
    priv, pub = generate_keypair()
    p = make_proposal()
    assert code_of(_eng(pub, license_expires=TODAY - timedelta(days=1)), _dec(priv, p), p) == "LICENSE_EXPIRED"


def test_reviewer_role_not_permitted_and_unknown_engineer():
    priv, pub = generate_keypair()
    p = make_proposal()
    assert code_of(_eng(pub, role="REVIEWER"), _dec(priv, p), p) == "ROLE_NOT_PERMITTED"
    assert code_of(None, _dec(priv, p), p) == "UNKNOWN_ENGINEER"


def test_key_revoked_missing_expired():
    priv, pub = generate_keypair()
    p = make_proposal()
    assert code_of(_eng(pub, key_revoked=True), _dec(priv, p), p) == "KEY_INVALID"
    assert code_of(_eng(""), _dec(priv, p), p) == "KEY_INVALID"
    assert code_of(_eng(pub, key_expires=TODAY - timedelta(days=1)), _dec(priv, p), p) == "KEY_INVALID"
    assert code_of(_eng("bm90LWEta2V5"), _dec(priv, p), p) == "KEY_INVALID"


def test_malformed_signature_is_bad_signature():
    priv, pub = generate_keypair()
    p = make_proposal()
    assert code_of(_eng(pub), _dec(priv, p, signature="AAAA"), p) == "BAD_SIGNATURE"
    assert not verify_signature(pub, "APPROVE", p.compute_hash(), "!!!notbase64")

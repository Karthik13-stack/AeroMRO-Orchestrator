import math
import pytest
from pydantic import ValidationError

from app.core.canonical import canonical, canonical_hash
from app.core.errors import EscalationRequired
from app.core.llm import MockLLM
from app.core.schemas import (ApplicabilityCheck, Citation, MandatoryTask, RAGPlan, RULEstimate,
                              WorkPackageProposal)
from app.core.validation import validate_with_retry
from tests.factories import make_proposal


def test_canonical_sorted_no_whitespace():
    assert canonical({"b": 1, "a": [True, None, "x"]}) == '{"a":[true,null,"x"],"b":1}'


def test_canonical_utf16_key_order():
    # U+1F600 (surrogates D83D) sorts before U+FF5E in UTF-16 order
    assert canonical({"～": 1, "\U0001F600": 2}).startswith('{"\U0001F600"')


@pytest.mark.parametrize("v,s", [(1.0, "1"), (0.5, "0.5"), (1e21, "1e+21"), (1e-7, "1e-7"), (123456789012345680000.0, "123456789012345680000"),
                                 (0.000001, "0.000001"), (-2.5, "-2.5"), (3.0e-10, "3e-10"), (1.5e300, "1.5e+300")])
def test_canonical_numbers_es6(v, s):
    assert canonical(v) == s


def test_canonical_rejects_nan_inf():
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            canonical({"x": bad})


def test_hash_changes_on_any_edit():
    p = make_proposal()
    h = p.compute_hash()
    p2 = p.model_copy(update={"rationale": p.rationale + "."})
    assert p2.compute_hash() != h
    assert canonical_hash(p.model_dump(mode="json")) == h


def test_proposal_status_is_draft_only():
    p = make_proposal()
    data = p.model_dump(mode="json")
    data["status"] = "APPROVED"
    with pytest.raises(ValidationError):
        WorkPackageProposal.model_validate(data)
    data["status"] = "TICKETED"
    with pytest.raises(ValidationError):
        WorkPackageProposal.model_validate(data)


def test_extra_fields_forbidden():
    data = make_proposal().model_dump(mode="json")
    data["ticket_id"] = "T-1"
    with pytest.raises(ValidationError):
        WorkPackageProposal.model_validate(data)


def _cite():
    return Citation(doc_id="D", revision="A", chunk_id="c1", text="SYNTHETIC x")


def _app(passed=True):
    return ApplicabilityCheck(msn_ok=True, part_number_ok=True, mod_status_ok=passed, passed=passed)


def test_task_requires_citation():
    with pytest.raises(ValidationError):
        MandatoryTask(task_id="t", doc_id="D", kind="AMM", title="x", description="y", citations=[], applicability=_app())


def test_task_requires_applicability_pass():
    with pytest.raises(ValidationError):
        MandatoryTask(task_id="t", doc_id="D", kind="AMM", title="x", description="y", citations=[_cite()], applicability=_app(False))


def test_task_ok():
    MandatoryTask(task_id="t", doc_id="D", kind="AMM", title="x", description="y", citations=[_cite()], applicability=_app())


def test_rul_p05_le_p50_and_ood_needs_recommendation():
    with pytest.raises(ValidationError):
        RULEstimate(component_id="c", p50_cycles=100, p05_cycles=200, damage_index=0.1, model_version="v", ood_flag=False)
    with pytest.raises(ValidationError):
        RULEstimate(component_id="c", p50_cycles=100, p05_cycles=50, damage_index=0.1, model_version="v", ood_flag=True)
    with pytest.raises(ValidationError):
        RULEstimate(component_id="c", p50_cycles=math.inf, p05_cycles=50, damage_index=0.1, model_version="v", ood_flag=False)
    RULEstimate(component_id="c", p50_cycles=100, p05_cycles=50, damage_index=0.1, model_version="v", ood_flag=True,
                conservative_recommendation="inspect within 50 cycles")


def test_retry_then_success():
    llm = MockLLM(flaky_failures=2)
    steps = []
    out = validate_with_retry(RAGPlan, lambda a, e: llm.complete_json("rag_plan", {}), task="rag_plan",
                              record=lambda ag, k, d: steps.append(k))
    assert out.queries
    assert steps == ["validation_retry", "validation_retry", "validation_ok"]


def test_retry_exhaustion_escalates():
    llm = MockLLM(flaky_failures=99)
    steps = []
    with pytest.raises(EscalationRequired):
        validate_with_retry(RAGPlan, lambda a, e: llm.complete_json("rag_plan", {}), task="rag_plan",
                            max_attempts=3, record=lambda ag, k, d: steps.append(k))
    assert steps == ["validation_retry"] * 3 + ["escalated"]
    assert llm.calls["rag_plan"] == 3


def test_invalid_data_never_returned():
    got = []
    with pytest.raises(EscalationRequired):
        validate_with_retry(RAGPlan, lambda a, e: {"queries": ["a"]}, task="t", record=lambda *x: got.append(x))

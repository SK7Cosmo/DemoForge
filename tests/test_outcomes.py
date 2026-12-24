"""DF-06 M02.1: semantic outcome domain and replay utilities.

Deterministic only: no browser, no clock and no FFmpeg. Descriptors and
assertion records are JSON-native dictionaries, exactly as the capture layer
produces them.
"""

import json

import pytest

from vouchreel.events import Event
from vouchreel.outcomes import (
    ASSERTION_REASON_STATUS, ASSERTION_REASONS, ASSERTION_STATUSES,
    OUTCOME_REASONS, OUTCOME_STATUSES, REASON_STATUS, STABILITY_STATUSES,
    assertion_id, assertion_result, assertion_status, changed_fields,
    conclusion, outcome_reason, outcome_status, outcomes_from, stability,
    unverified_changes, verified_claims, contradictions_from,
)


BOX = {"x": 10.0, "y": 20.0, "width": 30.0, "height": 40.0}


def descriptor(selector="#total", **fields):
    base = {
        "selector": selector, "count": 1, "present": True, "visible": True,
        "box": dict(BOX), "tag": "b", "role": None, "label": None,
        "text": "6", "value": None,
    }
    base.update(fields)
    return base


# ---------------------------------------------------------------------------
# Closed vocabularies
# ---------------------------------------------------------------------------

def test_vocabularies_are_closed_and_consistent():
    assert OUTCOME_STATUSES == ("verified", "failed", "inconclusive", "observed")
    assert ASSERTION_STATUSES == ("passed", "failed", "error", "not_evaluated")
    assert STABILITY_STATUSES == ("unknown", "stable", "unstable")
    assert OUTCOME_REASONS == (
        "no_assertions", "all_assertions_passed", "assertion_failed",
        "assertion_error", "target_missing", "page_unavailable", "capture_aborted",
    )
    assert ASSERTION_REASONS == (
        "expectation_met", "expectation_not_met", "invalid_selector",
        "page_unavailable", "target_detached", "descriptor_unavailable",
        "capture_aborted",
    )
    assert tuple(REASON_STATUS) == OUTCOME_REASONS
    assert tuple(ASSERTION_REASON_STATUS) == ASSERTION_REASONS
    assert set(REASON_STATUS.values()) == set(OUTCOME_STATUSES)
    assert set(ASSERTION_REASON_STATUS.values()) == set(ASSERTION_STATUSES)
    # The vocabularies stay distinct except where a condition truly applies
    # at both levels.
    assert set(OUTCOME_REASONS) & set(ASSERTION_REASONS) == {
        "page_unavailable", "capture_aborted"}


# ---------------------------------------------------------------------------
# Outcome status derivation (the authoritative truth table)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("assertions, aborted, expected", [
    # No assertions, step completed -> observed.
    ([], False, ("observed", "no_assertions")),
    # All evaluated assertions passed -> verified.
    (["passed"], False, ("verified", "all_assertions_passed")),
    (["passed", "passed", "passed"], False, ("verified", "all_assertions_passed")),
    # At least one assertion failed -> failed.
    (["failed"], False, ("failed", "assertion_failed")),
    (["passed", "failed"], False, ("failed", "assertion_failed")),
    # A definitive failure wins over evaluation errors.
    (["failed", "error"], False, ("failed", "assertion_failed")),
    (["error", "failed"], False, ("failed", "assertion_failed")),
    # No failure, at least one evaluation error -> inconclusive.
    (["error"], False, ("inconclusive", "assertion_error")),
    (["passed", "error"], False, ("inconclusive", "assertion_error")),
    (["error", "not_evaluated"], False, ("inconclusive", "assertion_error")),
    # Existing assertions that were not evaluated cannot be verified.
    (["not_evaluated"], False, ("inconclusive", "target_missing")),
    (["passed", "not_evaluated"], False, ("inconclusive", "target_missing")),
    # Capture aborted before evaluation -> inconclusive.
    ([], True, ("inconclusive", "capture_aborted")),
    (["passed"], True, ("inconclusive", "capture_aborted")),
    (["not_evaluated"], True, ("inconclusive", "capture_aborted")),
    # A failure that was actually evaluated is still definitive.
    (["failed"], True, ("failed", "assertion_failed")),
])
def test_outcome_truth_table(assertions, aborted, expected):
    assert (outcome_status(assertions, aborted),
            outcome_reason(assertions, aborted)) == expected


def test_assertion_records_and_status_strings_are_equivalent():
    records = [assertion_result(1, 1, "passed", kind="visible", selector="#save"),
               assertion_result(1, 2, "error", kind="text", selector="#total")]
    assert outcome_status(records) == outcome_status(["passed", "error"])
    assert outcome_reason(records) == "assertion_error"


@pytest.mark.parametrize("flags, assertions, expected", [
    ({}, [], ("observed", "no_assertions")),
    ({"target_missing": True}, [], ("inconclusive", "target_missing")),
    ({"page_unavailable": True}, [], ("inconclusive", "page_unavailable")),
    ({"page_unavailable": True, "target_missing": True}, [],
     ("inconclusive", "page_unavailable")),
    ({"page_unavailable": True}, ["error"], ("inconclusive", "page_unavailable")),
    ({"page_unavailable": True}, ["failed"], ("failed", "assertion_failed")),
    ({"target_missing": True}, ["passed"], ("inconclusive", "target_missing")),
    ({"target_missing": True}, ["failed"], ("failed", "assertion_failed")),
])
def test_outcome_context_reasons(flags, assertions, expected):
    assert (outcome_status(assertions, **flags),
            outcome_reason(assertions, **flags)) == expected


def test_unknown_assertion_status_is_rejected():
    with pytest.raises(ValueError, match="unknown assertion status"):
        outcome_status(["skipped"])
    with pytest.raises(ValueError, match="unknown assertion status"):
        outcome_status([{"status": "flaky"}])


# ---------------------------------------------------------------------------
# Deterministic assertion IDs
# ---------------------------------------------------------------------------

def test_assertion_ids_are_deterministic_and_unique():
    assert assertion_id(1, 1) == "step-1-a1"
    assert assertion_id(12, 3) == "step-12-a3"
    assert assertion_id(2, 1) == assertion_id(2, 1)
    generated = {assertion_id(step, position)
                 for step in range(1, 8) for position in range(1, 6)}
    assert len(generated) == 7 * 5


@pytest.mark.parametrize("step, position", [
    (0, 1), (1, 0), (-1, 1), (1, -1), (True, 1), (1, False),
    ("1", 1), (1, "1"), (1.5, 1), (1, None),
])
def test_assertion_ids_reject_invalid_positions(step, position):
    with pytest.raises(ValueError):
        assertion_id(step, position)


def test_assertion_result_shape_and_reserved_fields():
    result = assertion_result(3, 2, "passed", kind="text", selector="#total")
    assert result == {"id": "step-3-a2", "index": 2, "status": "passed",
                      "kind": "text", "selector": "#total"}
    assert list(result) == ["id", "index", "status", "kind", "selector"]
    reasoned = assertion_result(2, 1, "failed", reason="expectation_not_met")
    assert reasoned["reason"] == "expectation_not_met"
    with pytest.raises(ValueError, match="reserved"):
        assertion_result(1, 1, "passed", id="mine")
    with pytest.raises(ValueError, match="reserved"):
        assertion_result(1, 1, "passed", index=9)
    with pytest.raises(TypeError):
        assertion_result(1, 1, "passed", status="failed")
    with pytest.raises(ValueError, match="unknown assertion status"):
        assertion_result(1, 1, "skipped")
    with pytest.raises(ValueError, match="unknown assertion reason"):
        assertion_result(1, 1, "passed", reason="nope")


def test_assertion_reason_status_mapping():
    assert assertion_status("expectation_met") == "passed"
    assert assertion_status("expectation_not_met") == "failed"
    for reason in ("invalid_selector", "page_unavailable", "target_detached"):
        assert assertion_status(reason) == "error"
    for reason in ("descriptor_unavailable", "capture_aborted"):
        assert assertion_status(reason) == "not_evaluated"
    with pytest.raises(ValueError, match="unknown assertion reason"):
        assertion_status("assertion_error")


# ---------------------------------------------------------------------------
# Descriptor field comparison
# ---------------------------------------------------------------------------

def test_changed_fields_reports_in_canonical_order():
    before = descriptor()
    after = descriptor(text="7", value="x", box={"x": 0, "y": 0, "width": 1, "height": 1})
    changes = changed_fields(before, after)
    assert changes["changed"] == ["box", "text", "value"]
    assert changes["fields"]["text"] == {"before": "6", "after": "7"}
    assert changes["fields"]["value"] == {"before": None, "after": "x"}
    assert changed_fields(before, descriptor()) == {"changed": [], "fields": {}}


def test_changed_fields_handles_missing_and_null_descriptors():
    assert changed_fields(None, None) == {"changed": [], "fields": {}}
    # Absent keys compare as None, so explicit nulls are not changes.
    assert changed_fields(None, {"text": None}) == {"changed": [], "fields": {}}
    appeared = changed_fields(None, descriptor(text=None))
    assert appeared["changed"] == ["selector", "count", "present", "visible", "box", "tag"]
    assert appeared["fields"]["selector"] == {"before": None, "after": "#total"}
    # A descriptor disappearing is a change back to absent.
    gone = changed_fields(descriptor(), None)
    assert gone["fields"]["present"] == {"before": True, "after": None}


def test_changed_fields_includes_unknown_keys_deterministically():
    changes = changed_fields({"text": "a", "zeta": 1, "alpha": 2},
                             {"text": "a", "zeta": 3, "alpha": 2})
    assert changes["changed"] == ["zeta"]
    changes = changed_fields({"zeta": 1, "alpha": 2}, {"alpha": 3, "zeta": 1})
    assert changes["changed"] == ["alpha"]


def test_changed_fields_does_not_infer_semantic_success():
    changes = changed_fields(descriptor(count=1, present=True),
                             descriptor(count=0, present=False, visible=False, text=None))
    assert changes["changed"] == ["count", "present", "visible", "text"]
    assert set(changes) == {"changed", "fields"}
    assert not any(key in json.dumps(changes) for key in ("verified", "failed", "success"))


def test_changed_fields_rejects_non_descriptors():
    with pytest.raises(ValueError, match="before"):
        changed_fields([], {})
    with pytest.raises(ValueError, match="after"):
        changed_fields({}, "descriptor")


# ---------------------------------------------------------------------------
# Verified claims and unverified changes
# ---------------------------------------------------------------------------

def test_verified_claims_map_only_passed_assertions():
    assertions = [
        assertion_result(1, 1, "passed", kind="visible", selector="#save",
                         expected="Save"),
        assertion_result(1, 2, "failed", kind="text", selector="#total"),
        {"id": "step-1-a3", "status": "passed", "kind": "text", "selector": "#total"},
        {"id": "step-1-a4", "status": "not_evaluated", "kind": "value"},
    ]
    assert verified_claims(assertions) == [
        {"id": "step-1-a1", "kind": "visible", "selector": "#save"},
        {"id": "step-1-a3", "kind": "text", "selector": "#total"},
    ]


def test_verified_claims_never_duplicate_expectations():
    claim = verified_claims([assertion_result(
        1, 1, "passed", kind="url", selector=None, expected="https://example.com/?<redacted>")])[0]
    assert "expected" not in claim
    assert set(claim) == {"id", "kind", "selector"}


def test_unverified_change_classification():
    before = descriptor(text="6", visible=True)
    after = descriptor(text="7", visible=False)
    text_only = [assertion_result(1, 1, "passed", kind="text", selector="#total")]
    assert unverified_changes(before, after, text_only) == [
        {"selector": "#total", "field": "visible", "before": True, "after": False},
    ]
    both = text_only + [assertion_result(1, 2, "passed", kind="visible", selector="#total")]
    assert unverified_changes(before, after, both) == []
    # A failed assertion vouches for nothing.
    failed = [assertion_result(1, 1, "failed", kind="text", selector="#total")]
    assert [change["field"] for change in
            unverified_changes(before, after, failed)] == ["visible", "text"]
    # A passed assertion on another selector does not cover this descriptor.
    other = [assertion_result(1, 1, "passed", kind="text", selector="#other")]
    assert [change["field"] for change in
            unverified_changes(before, after, other)] == ["visible", "text"]
    assert unverified_changes(None, None) == []


# ---------------------------------------------------------------------------
# Contradiction detection (M2.4 Slice 1B)
# ---------------------------------------------------------------------------

def test_contradiction_verified_visible_claim_refuted_by_after_descriptor():
    """A passed ``visible`` claim contradicted by captured ``visible: false``."""
    assertions = [assertion_result(1, 1, "passed", kind="visible", selector="#total")]
    after = {"assertions": [{"selector": "#total", "visible": False}]}
    contradictions = contradictions_from(assertions, after=after)
    assert contradictions == [{
        "selector": "#total",
        "kind": "visible",
        "claim": "visible",
        "observed": False,
        "field": "visible",
    }]


def test_contradiction_verified_hidden_claim_refuted_by_after_descriptor():
    """A passed ``hidden`` claim contradicted by captured ``visible: true``."""
    assertions = [assertion_result(1, 1, "passed", kind="hidden", selector="#total")]
    after = {"assertions": [{"selector": "#total", "visible": True}]}
    contradictions = contradictions_from(assertions, after=after)
    assert contradictions == [{
        "selector": "#total",
        "kind": "hidden",
        "claim": "hidden",
        "observed": True,
        "field": "visible",
    }]


def test_contradiction_matching_evidence_is_not_a_contradiction():
    """Passed claim whose descriptor agrees: no contradiction."""
    assertions = [assertion_result(1, 1, "passed", kind="visible", selector="#total")]
    after = {"assertions": [{"selector": "#total", "visible": True}]}
    assert contradictions_from(assertions, after=after) == []


def test_contradiction_unrelated_change_is_not_a_contradiction():
    """A changed field the assertion does not claim must not contradict."""
    assertions = [assertion_result(1, 1, "passed", kind="visible", selector="#total")]
    after = {"assertions": [{"selector": "#total", "visible": True, "text": "7"}]}
    assert contradictions_from(assertions, after=after) == []


def test_contradiction_missing_evidence_is_not_a_contradiction():
    """Absent descriptor or unknowable field is left unclassified."""
    assertions = [assertion_result(1, 1, "passed", kind="visible", selector="#total")]
    assert contradictions_from(assertions, after=None) == []
    assert contradictions_from(assertions, after={"assertions": []}) == []
    assert contradictions_from(assertions,
                               after={"assertions": [{"selector": "#total"}]}) == []


def test_contradiction_only_passed_assertions_are_claims():
    """Failed/error/not_evaluated assertions never produce claims or contradictions."""
    assertions = [
        assertion_result(1, 1, "failed", kind="visible", selector="#total"),
        assertion_result(1, 2, "error", kind="visible", selector="#progress"),
        assertion_result(1, 3, "not_evaluated", kind="visible", selector="#task-dialog"),
    ]
    after = {
        "assertions": [
            {"selector": "#total", "visible": False},
            {"selector": "#progress", "visible": False},
            {"selector": "#task-dialog", "visible": False},
        ]
    }
    assert contradictions_from(assertions, after=after) == []


def test_contradiction_multiple_claims_one_contradicted():
    """Only the contradicted claim is reported; matching claims are silent."""
    assertions = [
        assertion_result(1, 1, "passed", kind="visible", selector="#total"),
        assertion_result(1, 2, "passed", kind="visible", selector="#progress"),
        assertion_result(1, 3, "passed", kind="hidden", selector="#task-dialog"),
    ]
    after = {
        "assertions": [
            {"selector": "#total", "visible": False},   # contradicted
            {"selector": "#progress", "visible": True}, # matches
            {"selector": "#task-dialog", "visible": False}, # matches (hidden)
        ]
    }
    contradictions = contradictions_from(assertions, after=after)
    assert len(contradictions) == 1
    assert contradictions[0]["selector"] == "#total"
    assert contradictions[0]["kind"] == "visible"


def test_contradiction_non_visibility_claims_left_unclassified():
    """Text/value/url claims are not compared; no contradiction raised."""
    assertions = [
        assertion_result(1, 1, "passed", kind="text", selector="#total"),
        assertion_result(1, 2, "passed", kind="value", selector="#task-title"),
        assertion_result(1, 3, "passed", kind="url", selector=None),
    ]
    after = {
        "assertions": [
            {"selector": "#total", "visible": True, "text": "99"},
            {"selector": "#task-title", "visible": True, "value": "other"},
        ]
    }
    assert contradictions_from(assertions, after=after) == []


def test_conclusion_carries_computed_contradictions():
    """conclusion() passes caller-supplied contradictions through unchanged."""
    contradictions = [{"selector": "#total", "kind": "visible", "claim": "visible",
                       "observed": False, "field": "visible"}]
    result = conclusion(1, contradictions=contradictions)
    assert result["contradictions"] == contradictions
    assert result["contradictions"] is not contradictions


# ---------------------------------------------------------------------------
# Conclusion builder
# ---------------------------------------------------------------------------

def test_conclusion_shape_and_defaults():
    before = descriptor()
    result = conclusion(1, [assertion_result(1, 1, "passed", kind="text",
                                             selector="#total")],
                        before=before, after=descriptor())
    assert result == {
        "step": 1,
        "status": "verified",
        "reason": "all_assertions_passed",
        "assertions": [{"id": "step-1-a1", "status": "passed",
                        "kind": "text", "selector": "#total"}],
        "verified_claims": [{"id": "step-1-a1", "kind": "text", "selector": "#total"}],
        "unverified_changes": [],
        "contradictions": [],
        "warnings": [],
        "stability": {"status": "stable", "changed": []},
    }
    json.dumps(result)  # JSON-native by construction.


def test_conclusion_defaults_for_observed_and_aborted():
    observed = conclusion(2, before=None, after=None)
    assert observed["status"] == "observed"
    assert observed["reason"] == "no_assertions"
    assert observed["verified_claims"] == []
    assert observed["unverified_changes"] == []
    assert observed["contradictions"] == [] and observed["warnings"] == []
    assert observed["stability"] == {"status": "unknown", "changed": []}
    aborted = conclusion(None, [], aborted=True)
    assert (aborted["status"], aborted["reason"]) == ("inconclusive", "capture_aborted")
    assert aborted["step"] is None


def test_conclusion_never_manufactures_verification():
    result = conclusion(3, before=descriptor(text="6"),
                        after=descriptor(text="7"))
    assert result["status"] == "observed"
    assert result["verified_claims"] == []
    assert result["unverified_changes"] == [
        {"selector": "#total", "field": "text", "before": "6", "after": "7"},
    ]
    assert result["stability"] == {"status": "unstable", "changed": ["text"]}


def test_conclusion_carries_caller_metadata_as_copies():
    warnings = ["text truncated"]
    contradictions = [{"field": "visible", "claim": "step-1-a1"}]
    result = conclusion(1, warnings=warnings, contradictions=contradictions)
    assert result["warnings"] == warnings and result["contradictions"] == contradictions
    assert result["warnings"] is not warnings
    assert result["contradictions"] is not contradictions


def test_conclusion_records_context_reasons():
    missing = conclusion(4, target_missing=True)
    assert (missing["status"], missing["reason"]) == ("inconclusive", "target_missing")
    unavailable = conclusion(5, page_unavailable=True)
    assert (unavailable["status"], unavailable["reason"]) == (
        "inconclusive", "page_unavailable")
    failed = conclusion(6, ["failed"], aborted=True, page_unavailable=True)
    assert (failed["status"], failed["reason"]) == ("failed", "assertion_failed")


def test_conclusion_rejects_malformed_assertions():
    with pytest.raises(ValueError, match="unknown assertion status"):
        conclusion(1, [{"id": "step-1-a1"}])


# ---------------------------------------------------------------------------
# Stability defaults
# ---------------------------------------------------------------------------

def test_stability_defaults():
    assert stability(None, None) == {"status": "unknown", "changed": []}
    assert stability(None, descriptor()) == {"status": "unknown", "changed": []}
    assert stability(descriptor(), None) == {"status": "unknown", "changed": []}
    assert stability(descriptor(), descriptor()) == {"status": "stable", "changed": []}
    assert stability(descriptor(), descriptor(count=2)) == {
        "status": "unstable", "changed": ["count"]}


# ---------------------------------------------------------------------------
# Outcome replay
# ---------------------------------------------------------------------------

def conclusion_event(step, status="verified"):
    return Event("outcome_concluded", float(step), step,
                 {"step": step, "status": status, "reason": "all_assertions_passed"})


def test_outcomes_from_empty_and_historical_events():
    assert outcomes_from([]) == []
    historical = [
        Event("capture_meta", 0.0, None, {"schema": 2}),
        Event("navigation", 0.1, None, {"url": "file:///fixture/index.html"}),
        Event("outcome_captured", 0.2, 1, {"target": {"before": None, "after": None}}),
        Event("step_passed", 0.3, 1, {"url": "file:///fixture/index.html"}),
    ]
    assert outcomes_from(historical) == []


def test_outcomes_from_ignores_unknown_event_kinds():
    events = [
        Event("outcome_concluded", 1.0, 1, {"step": 1}),
        Event("outcome_reframed", 1.5, 1, {"step": 1}),
        Event("outcome_concluded_v2", 2.0, 2, {"step": 2}),
        Event("outcome_concluded", 3.0, 3, {"step": 3}),
    ]
    assert outcomes_from(events) == [{"step": 1}, {"step": 3}]


def test_outcomes_from_preserves_order_and_accepts_raw_records():
    events = [conclusion_event(1, "verified"), conclusion_event(2, "failed"),
              conclusion_event(3, "inconclusive")]
    assert [outcome["step"] for outcome in outcomes_from(events)] == [1, 2, 3]
    raw = [{"kind": "outcome_concluded", "time": 4.0, "step": 4,
            "data": {"step": 4, "status": "observed"}},
           {"kind": "step_passed", "time": 5.0, "step": 4, "data": {}}]
    assert outcomes_from(raw) == [{"step": 4, "status": "observed"}]


def test_outcomes_from_skips_missing_payloads_and_returns_copies():
    event = conclusion_event(1)
    assert outcomes_from([Event("outcome_concluded", 1.0, 1, {})]) == [{}]
    assert outcomes_from([Event("outcome_concluded", 1.0, 1, None)]) == []
    replayed = outcomes_from([event])[0]
    replayed["status"] = "tampered"
    assert event.data["status"] == "verified"

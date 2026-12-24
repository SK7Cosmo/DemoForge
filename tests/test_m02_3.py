"""DF-06 M02.3: semantic outcomes for failed and aborted executions."""

import json
from pathlib import Path

import pytest

from vouchreel.browser import PlaywrightCapture, evaluate_assertion, perform, _StepRun, _complete_step
from vouchreel.config import Action, Assertion, load_project
from vouchreel.effects import DOMEffects
from vouchreel.events import EventLog, read_events
from vouchreel.outcomes import (
    assertion_result, conclusion, outcome_reason, outcome_status, outcomes_from,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "workflow.yaml"


def load_example_project(timeout_ms=1000):
    project = load_project(EXAMPLE)
    project.timeout_ms = timeout_ms
    return project


def read_event_log(directory):
    text = (Path(directory) / "events.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def kinds_of(events):
    return [event["kind"] if isinstance(event, dict) else event.kind for event in events]


def find(events, kind):
    return [event for event in events
            if (event.get("kind") if isinstance(event, dict) else event.kind) == kind]


def failing_workflow():
    return [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="99")],
    )]


# ---------------------------------------------------------------------------
# Genuine mismatch: failed assertion, failure-path capture and conclusion
# ---------------------------------------------------------------------------

def test_genuine_mismatch_emits_failed_assertion(tmp_path):
    project = load_example_project()
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    assert kinds_of(events) == [
        "capture_meta", "navigation", "step_started", "story_start",
        "action_performed", "assertion_failed", "outcome_captured",
        "outcome_concluded", "step_failed",
    ]
    failed = find(events, "assertion_failed")[0]
    assert failed["data"]["id"] == "step-1-a1"
    assert failed["data"]["status"] == "failed"
    assert failed["data"]["reason"] == "expectation_not_met"
    assert isinstance(failed["data"]["duration_ms"], (int, float))


def test_failed_assertion_payload_fields(tmp_path):
    project = load_example_project()
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    data = find(read_event_log(tmp_path), "assertion_failed")[0]["data"]
    assert {"id", "status", "reason", "duration_ms", "assertion", "target"} <= set(data)
    assert data["id"] == "step-1-a1"
    assert data["status"] == "failed"
    assert data["reason"] == "expectation_not_met"
    assert "duration_ms" in data
    assert data["assertion"]["kind"] == "text"
    assert data["assertion"]["selector"] == "#total"
    assert data["assertion"]["expected"] == "99"
    assert data["target"]["selector"] == "#total"
    assert data["target"]["present"] is True


# ---------------------------------------------------------------------------
# Invalid selector and missing target
# ---------------------------------------------------------------------------

def test_invalid_selector_is_an_evaluation_error(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="visible", selector="::not-a-selector::")],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    error = find(events, "assertion_error")[0]
    assert error["data"]["id"] == "step-1-a1"
    assert error["data"]["status"] == "error"
    assert error["data"]["reason"] == "invalid_selector"
    concluded = find(events, "outcome_concluded")[0]["data"]
    assert (concluded["status"], concluded["reason"]) == ("inconclusive", "assertion_error")
    assert concluded["assertions"][0]["status"] == "error"


def test_missing_action_target_concludes_target_missing(tmp_path):
    project = load_example_project()
    project.workflow = [Action(action="click", selector="#does-not-exist", pause=0)]
    with pytest.raises(Exception):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    assert kinds_of(events) == [
        "capture_meta", "navigation", "step_started", "outcome_concluded",
        "step_failed",
    ]
    assert not find(events, "outcome_captured")
    concluded = find(events, "outcome_concluded")[0]["data"]
    assert (concluded["status"], concluded["reason"]) == ("inconclusive", "target_missing")


def test_assertion_on_missing_selector_is_target_detached(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="visible", selector="#missing")],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    error = find(events, "assertion_error")[0]
    assert error["data"]["status"] == "error"
    assert error["data"]["reason"] == "target_detached"
    concluded = find(events, "outcome_concluded")[0]["data"]
    assert (concluded["status"], concluded["reason"]) == ("inconclusive", "assertion_error")


# ---------------------------------------------------------------------------
# Early stop: remaining assertions are not evaluated
# ---------------------------------------------------------------------------

def test_later_assertions_after_early_stop_are_not_evaluated(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[
            Assertion(kind="text", selector="#total", expected="99"),
            Assertion(kind="visible", selector="#progress"),
        ],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    not_evaluated = find(events, "assertion_not_evaluated")
    assert [event["data"]["id"] for event in not_evaluated] == ["step-1-a2"]
    assert not_evaluated[0]["data"]["status"] == "not_evaluated"
    assert not_evaluated[0]["data"]["reason"] == "descriptor_unavailable"
    concluded = find(events, "outcome_concluded")[0]["data"]
    assert [record["id"] for record in concluded["assertions"]] == [
        "step-1-a1", "step-1-a2"]
    assert [record["status"] for record in concluded["assertions"]] == [
        "failed", "not_evaluated"]
    captured = find(events, "outcome_captured")[0]["data"]
    assert [record["id"] for record in captured["assertions"]] == [
        "step-1-a1", "step-1-a2"]
    assert [record["status"] for record in captured["assertions"]] == [
        "failed", "not_evaluated"]


# ---------------------------------------------------------------------------
# Page unavailable: classification from observable facts only
# ---------------------------------------------------------------------------

class _ClosedPage:
    def is_closed(self):
        return True

    def locator(self, selector):
        raise RuntimeError("Target page, context or browser has been closed")


def test_page_unavailable_classification_is_observable():
    page = _ClosedPage()
    assertion = Assertion(kind="visible", selector="#total")
    record, error = evaluate_assertion(page, assertion, 1, 1, 500)
    assert record["id"] == "step-1-a1"
    assert record["status"] == "error"
    assert record["reason"] == "page_unavailable"
    assert isinstance(error, RuntimeError)


# ---------------------------------------------------------------------------
# Failure-path outcome_captured keeps the M02.2 fields
# ---------------------------------------------------------------------------

def test_failure_path_outcome_captured_preserves_m02_2_fields(tmp_path):
    project = load_example_project()
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    data = find(read_event_log(tmp_path), "outcome_captured")[0]["data"]
    assert data["phase"] == "failed"
    assert data["outcome_id"] == "step-1"
    assert {"target", "assertions", "observed", "context", "url"} <= set(data)
    assert set(data["target"]) == {"before", "after"}
    record = data["assertions"][0]
    assert {"index", "kind", "selector", "expected", "before", "after",
            "id", "status"} <= set(record)
    assert record["id"] == "step-1-a1"
    assert record["status"] == "failed"


# ---------------------------------------------------------------------------
# Exactly one terminal conclusion, and step_failed last with safe codes
# ---------------------------------------------------------------------------

def test_exactly_one_terminal_conclusion_on_failure(tmp_path):
    project = load_example_project()
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    concluded = find(events, "outcome_concluded")
    assert len(concluded) == 1
    assert [event["step"] for event in concluded] == [1]
    last = events[-1]
    assert last["kind"] == "step_failed"
    assert last["step"] == 1
    assert last["data"]["error"] == {
        "category": "assertion", "reason": "expectation_not_met"}


def test_step_failed_never_persists_raw_exception_text(tmp_path):
    project = load_example_project()
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    for secret in ("Locator expected to contain text", "Call log", "Actual value"):
        assert secret not in text


def test_original_exception_propagates(tmp_path):
    project = load_example_project()
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError, match="Locator expected to contain text"):
        PlaywrightCapture().capture(project, tmp_path)


# ---------------------------------------------------------------------------
# Secondary evidence failure must not mask the original exception
# ---------------------------------------------------------------------------

def test_secondary_evidence_failure_does_not_mask_original(monkeypatch, tmp_path):
    project = load_example_project()
    step = Action(action="wait", pause=0,
                  assertions=[Assertion(kind="url", expected="http://example.com/")])
    calls = {"count": 0}

    def fake_snapshot(page, step, project):
        calls["count"] += 1
        if calls["count"] >= 2:
            raise RuntimeError("evidence collection failed")
        return {"target": None,
                "assertions": [None for _ in step.assertions],
                "observed": [None for _ in step.observe],
                "context": None,
                "url": None}

    monkeypatch.setattr("vouchreel.browser.snapshot", fake_snapshot)

    def fake_check_assertion(page, assertion, timeout):
        raise AssertionError("original assertion failure")

    monkeypatch.setattr("vouchreel.browser.check_assertion", fake_check_assertion)

    log = EventLog(tmp_path / "events.jsonl")
    with pytest.raises(AssertionError):
        perform(None, step, project, DOMEffects(), log, 1)
    concluded = [event for event in log.events if event.kind == "outcome_concluded"]
    assert len(concluded) == 1
    assert concluded[0].data["status"] == "failed"
    assert concluded[0].data["reason"] == "assertion_failed"


# ---------------------------------------------------------------------------
# Privacy on synthetic pages and URLs
# ---------------------------------------------------------------------------

def test_synthetic_page_secrets_are_absent_from_events(tmp_path):
    html = tmp_path / "page.html"
    html.write_text(
        '<input id="pw" type="password" value="hunter2">'
        '<input id="key" type="text" name="api-key" value="sk-live-123">'
        '<input id="card" type="text" name="card-number" value="4111111111111111">'
        '<input id="mail" type="text" name="email" value="person@example.com">'
    )
    project = load_example_project()
    project.url = html.as_uri()
    project.capture.semantics = "text"
    project.workflow = [Action(action="wait", pause=0,
                                observe=["#pw", "#key", "#card", "#mail"])]
    PlaywrightCapture().capture(project, tmp_path / "out")
    text = (tmp_path / "out" / "events.jsonl").read_text(encoding="utf-8")
    for secret in ("hunter2", "sk-live-123", "4111111111111111", "person@example.com"):
        assert secret not in text


def test_url_secrets_stay_sanitized_on_the_failure_path(tmp_path):
    secret_token = "failure-url-secret"
    secret_key = "failure-url-key"
    project = load_example_project()
    project.url = f"{project.url}?access_token={secret_token}&api_key={secret_key}#frag"
    project.workflow = failing_workflow()
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert secret_token not in text
    assert secret_key not in text
    assert "#frag" not in text
    captured = find(read_event_log(tmp_path), "outcome_captured")[0]["data"]
    assert captured["url"]["before"].endswith("?<redacted>#<redacted>")
    assert captured["url"]["after"] == captured["url"]["before"]


# ---------------------------------------------------------------------------
# M02.2 regression: successful steps keep the completed phase
# ---------------------------------------------------------------------------

def test_m02_2_success_path_is_preserved(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
    )]
    result = PlaywrightCapture().capture(project, tmp_path)
    events = result.events
    passed = find(events, "assertion_passed")[0]
    assert passed.data["id"] == "step-1-a1"
    assert passed.data["status"] == "passed"
    assert passed.data["reason"] == "expectation_met"
    assert isinstance(passed.data["duration_ms"], (int, float))
    captured = find(events, "outcome_captured")[0]
    assert captured.data["phase"] == "completed"
    concluded = find(events, "outcome_concluded")[0]
    assert (concluded.data["status"], concluded.data["reason"]) == (
        "verified", "all_assertions_passed")
    kinds = [event.kind for event in events]
    assert kinds.index("story_end") < kinds.index("step_passed")


def test_schema_compatibility_and_outcome_replay(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
    )]
    PlaywrightCapture().capture(project, tmp_path)
    events = read_events(tmp_path / "events.jsonl")
    assert events[0].kind == "capture_meta"
    assert events[0].data["schema"] == 2
    outcomes = outcomes_from(events)
    assert len(outcomes) == 1
    assert outcomes[0]["status"] == "verified"
    assert outcomes_from([]) == []


# ---------------------------------------------------------------------------
# Additional focused coverage for the M02.3 failure semantics
# ---------------------------------------------------------------------------

def test_error_status_payload_fields(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="visible", selector="::not-a-selector::")],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    data = find(read_event_log(tmp_path), "assertion_error")[0]["data"]
    assert {"id", "status", "reason", "duration_ms", "assertion", "target"} <= set(data)
    assert data["id"] == "step-1-a1"
    assert data["status"] == "error"
    assert data["reason"] == "invalid_selector"


def test_detached_target_conclusion_is_inconclusive_assertion_error(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="visible", selector="#missing")],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    concluded = find(read_event_log(tmp_path), "outcome_concluded")[0]["data"]
    assert (concluded["status"], concluded["reason"]) == ("inconclusive", "assertion_error")
    assert concluded["assertions"][0]["status"] == "error"


def test_multiple_remaining_assertions_get_not_evaluated_ids(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[
            Assertion(kind="text", selector="#total", expected="99"),
            Assertion(kind="visible", selector="#progress"),
            Assertion(kind="visible", selector="#task-dialog"),
        ],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    not_evaluated = find(read_event_log(tmp_path), "assertion_not_evaluated")
    assert [event["data"]["id"] for event in not_evaluated] == [
        "step-1-a2", "step-1-a3"]


def test_failure_ordering_keeps_not_evaluated_before_outcome_captured(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[
            Assertion(kind="text", selector="#total", expected="99"),
            Assertion(kind="visible", selector="#progress"),
        ],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    assert kinds_of(read_event_log(tmp_path)) == [
        "capture_meta", "navigation", "step_started", "story_start",
        "action_performed", "assertion_failed", "assertion_not_evaluated",
        "outcome_captured", "outcome_concluded", "step_failed",
    ]


def test_safe_step_error_uses_closed_vocabulary():
    from vouchreel.browser import safe_step_error

    assert safe_step_error(AssertionError("secret text")) == {
        "category": "assertion", "reason": "expectation_not_met"}
    assert safe_step_error(TimeoutError("timed out")) == {
        "category": "timeout", "reason": "timeout"}
    TargetClosedError = type("TargetClosedError", (Exception,), {})
    assert safe_step_error(TargetClosedError()) == {
        "category": "page", "reason": "page_unavailable"}
    assert safe_step_error(RuntimeError("no visible bounding box")) == {
        "category": "target", "reason": "target_missing"}
    assert safe_step_error(ValueError("whatever")) == {
        "category": "unknown", "reason": "unknown"}


def test_failure_path_outcome_captured_includes_target_before_and_after(tmp_path):
    project = load_example_project()
    project.workflow = [Action(
        action="wait", selector="#total", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="99")],
    )]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    data = find(read_event_log(tmp_path), "outcome_captured")[0]["data"]
    assert data["target"]["before"]["selector"] == "#total"
    assert data["target"]["after"]["selector"] == "#total"
    assert data["target"]["before"]["present"] is True
    assert data["target"]["after"]["present"] is True


# ---------------------------------------------------------------------------
# M2.4 Slice 1A: execution-state reconciliation
#
# A failed execution must never conclude ``verified``. These tests pin the
# mapping of an execution error onto the existing outcome vocabulary.
# ---------------------------------------------------------------------------

def test_execution_error_prevents_verified_conclusion():
    """All assertions passed but execution failed: inconclusive, never verified."""
    assertions = [assertion_result(1, 1, "passed", kind="text", selector="#total")]
    assert (outcome_status(assertions, execution_failed=True),
            outcome_reason(assertions, execution_failed=True)) == (
                "inconclusive", "capture_aborted")


def test_execution_error_with_some_passed_assertions():
    """One passed and one not evaluated, execution failed: inconclusive, never verified."""
    assertions = [
        assertion_result(1, 1, "passed", kind="text", selector="#total"),
        assertion_result(1, 2, "not_evaluated", kind="visible", selector="#progress"),
    ]
    assert (outcome_status(assertions, execution_failed=True),
            outcome_reason(assertions, execution_failed=True)) == (
                "inconclusive", "capture_aborted")


def test_execution_error_does_not_override_failed_assertion():
    """A definitive assertion failure still wins over an execution error."""
    assertions = [assertion_result(1, 1, "failed", kind="text", selector="#total")]
    assert (outcome_status(assertions, execution_failed=True),
            outcome_reason(assertions, execution_failed=True)) == (
                "failed", "assertion_failed")


def test_execution_error_with_page_unavailable_stays_page_unavailable():
    """Page unavailable is more specific than a generic execution error."""
    assert (outcome_status([], execution_failed=True, page_unavailable=True),
            outcome_reason([], execution_failed=True, page_unavailable=True)) == (
                "inconclusive", "page_unavailable")


def test_execution_error_with_target_missing_stays_target_missing():
    """Target missing is more specific than a generic execution error."""
    assert (outcome_status([], execution_failed=True, target_missing=True),
            outcome_reason([], execution_failed=True, target_missing=True)) == (
                "inconclusive", "target_missing")


def test_execution_error_no_assertions_is_not_observed():
    """No assertions and execution failed: inconclusive, not observed."""
    assert (outcome_status([], execution_failed=True),
            outcome_reason([], execution_failed=True)) == (
                "inconclusive", "capture_aborted")


def test_conclusion_carries_execution_failed_through():
    """conclusion() reflects execution_failed in status and reason."""
    assertions = [assertion_result(1, 1, "passed", kind="text", selector="#total")]
    result = conclusion(1, assertions, execution_failed=True)
    assert result["step"] == 1
    assert result["status"] == "inconclusive"
    assert result["reason"] == "capture_aborted"
    # The passed assertion is still a verified claim; only the step-level
    # conclusion is inconclusive because execution did not complete cleanly.
    assert result["verified_claims"] == [
        {"id": "step-1-a1", "kind": "text", "selector": "#total"},
    ]


def test_complete_step_execution_error_after_passed_assertions(tmp_path):
    """_complete_step with passed assertions + execution error does not conclude verified."""
    step = Action(action="wait", pause=0,
                  assertions=[Assertion(kind="text", selector="#total", expected="5")])
    run = _StepRun(1, step)
    run.records = [assertion_result(1, 1, "passed", kind="text", selector="#total")]
    run.error = RuntimeError("action failed")
    run.story_started = True
    run.before = {
        "target": None, "assertions": [None], "observed": [], "context": None, "url": None,
    }
    run.after = {
        "target": None, "assertions": [None], "observed": [], "context": None, "url": None,
    }
    log = EventLog(tmp_path / "events.jsonl")
    _complete_step(run, log)
    concluded = [e for e in log.events if e.kind == "outcome_concluded"]
    assert len(concluded) == 1
    assert concluded[0].data["status"] == "inconclusive"
    assert concluded[0].data["reason"] == "capture_aborted"
    captured = [e for e in log.events if e.kind == "outcome_captured"]
    assert len(captured) == 1
    assert captured[0].data["phase"] == "failed"


def test_action_time_exception_after_target_resolved_is_inconclusive(tmp_path):
    """Action fails after the target resolved: execution error -> inconclusive, never verified.

    Step 1 opens the task dialog. Step 2 resolves the visible ``#task-owner``
    select but the requested option does not exist, so the action raises after
    the target was already observable (not target_missing, not page_unavailable).
    """
    project = load_example_project()
    project.timeout_ms = 1500
    project.workflow = [
        Action(action="click", selector="#new-task", pause=0),
        Action(action="select", selector="#task-owner", text="NotAnOption", pause=0,
               assertions=[Assertion(kind="visible", selector="#total")]),
    ]
    with pytest.raises(Exception):
        PlaywrightCapture().capture(project, tmp_path)
    events = read_event_log(tmp_path)
    concluded = find(events, "outcome_concluded")[1]["data"]
    assert concluded["status"] == "inconclusive"
    assert concluded["reason"] == "capture_aborted"
    assert concluded["status"] != "verified"
    assert [e["step"] for e in find(events, "outcome_concluded")] == [1, 2]
    # Step 1 passed; step 2 failed, so it has no step_passed and ends in
    # step_failed.
    step2_events = [e for e in events if e["step"] == 2]
    assert not any(e["kind"] == "step_passed" for e in step2_events)
    assert any(e["kind"] == "step_failed" for e in step2_events)


def test_complete_step_populates_contradiction_for_refuted_visible_claim(tmp_path):
    """_complete_step records a contradiction when evidence refutes a passed claim."""
    step = Action(action="wait", pause=0,
                  assertions=[Assertion(kind="visible", selector="#total")])
    run = _StepRun(1, step)
    run.records = [assertion_result(1, 1, "passed", kind="visible", selector="#total")]
    run.story_started = True
    run.before = {
        "target": None, "assertions": [{"selector": "#total", "visible": True}],
        "observed": [], "context": None, "url": None,
    }
    run.after = {
        "target": None, "assertions": [{"selector": "#total", "visible": False}],
        "observed": [], "context": None, "url": None,
    }
    log = EventLog(tmp_path / "events.jsonl")
    _complete_step(run, log)
    concluded = [e for e in log.events if e.kind == "outcome_concluded"]
    assert len(concluded) == 1
    assert concluded[0].data["status"] == "verified"
    assert concluded[0].data["reason"] == "all_assertions_passed"
    assert concluded[0].data["contradictions"] == [{
        "selector": "#total",
        "kind": "visible",
        "claim": "visible",
        "observed": False,
        "field": "visible",
    }]


def test_complete_step_no_contradiction_when_evidence_matches(tmp_path):
    """Matching evidence yields an empty contradictions list."""
    step = Action(action="wait", pause=0,
                  assertions=[Assertion(kind="visible", selector="#total")])
    run = _StepRun(1, step)
    run.records = [assertion_result(1, 1, "passed", kind="visible", selector="#total")]
    run.story_started = True
    run.before = {
        "target": None, "assertions": [{"selector": "#total", "visible": True}],
        "observed": [], "context": None, "url": None,
    }
    run.after = {
        "target": None, "assertions": [{"selector": "#total", "visible": True}],
        "observed": [], "context": None, "url": None,
    }
    log = EventLog(tmp_path / "events.jsonl")
    _complete_step(run, log)
    concluded = [e for e in log.events if e.kind == "outcome_concluded"]
    assert len(concluded) == 1
    assert concluded[0].data["contradictions"] == []

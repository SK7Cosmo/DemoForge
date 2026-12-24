from pathlib import Path
import json

import pytest

from vouchreel.browser import (
    PlaywrightCapture, check_assertion, describe, explore, framing, launch,
    sync_playwright,
)
from vouchreel.config import Action, Assertion, load_project
from vouchreel.outcomes import outcomes_from


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "workflow.yaml"


def capture_steps(directory, actions, project=None):
    """Capture the example project with a replacement workflow."""
    project = project or load_project(EXAMPLE)
    project.workflow = actions
    return PlaywrightCapture().capture(project, directory)


def events_of(result, kind):
    return [event for event in result.events if event.kind == kind]


def test_real_browser_exploration():
    result = explore(load_project(EXAMPLE))
    assert "Launch workspace" in result["title"] or "Relay" in result["title"]
    assert any(item["id"] == "new-task" and item["box"]["width"] > 0 for item in result["elements"])
    assert "New task" in result["accessibility"]


def test_real_browser_assertion_failure():
    config = load_project(EXAMPLE)
    with sync_playwright() as playwright:
        browser = launch(playwright, config)
        try:
            page = browser.new_page()
            page.goto(config.url)
            with pytest.raises(AssertionError):
                check_assertion(page, Assertion(kind="text", selector="#total", expected="99"), 500)
        finally:
            browser.close()


def test_modal_dialog_is_included_in_framing():
    config = load_project(EXAMPLE)
    with sync_playwright() as playwright:
        browser = launch(playwright, config)
        try:
            page = browser.new_page(viewport={"width": config.viewport_width,
                                              "height": config.viewport_height})
            page.goto(config.url)
            page.click("#new-task")
            box = page.locator("#task-title").bounding_box()
            frame = framing(page, box)
            dialog = page.locator("#task-dialog").bounding_box()
            assert frame is not None
            assert frame["width"] >= dialog["width"] - 1
            assert frame["height"] >= dialog["height"] - 1
            # The target stays inside the context frame.
            assert frame["x"] <= box["x"] and frame["y"] <= box["y"]
        finally:
            browser.close()


def test_modal_dialog_framing_is_configurable():
    config = load_project(EXAMPLE)
    with sync_playwright() as playwright:
        browser = launch(playwright, config)
        try:
            page = browser.new_page(viewport={"width": config.viewport_width,
                                              "height": config.viewport_height})
            page.set_content(
                '<div role="dialog" style="position:absolute;left:100px;top:100px;'
                'width:400px;height:300px"></div>'
                '<div id="target" style="position:absolute;left:150px;top:150px;'
                'width:40px;height:20px"></div>'
            )
            box = page.locator("#target").bounding_box()
            # The default selector finds no native modal dialog.
            assert framing(page, box) is None
            frame = framing(page, box, 'div[role="dialog"]')
            assert frame is not None
            assert frame["x"] <= 100 and frame["y"] <= 100
            assert frame["width"] >= 400 and frame["height"] >= 300
            assert frame["x"] <= box["x"] and frame["y"] <= box["y"]
        finally:
            browser.close()


def test_overlay_context_follows_native_dialog_only():
    from vouchreel.effects import DOMEffects

    config = load_project(EXAMPLE)
    layer_parent = ("() => document.querySelector('div[aria-hidden=\"true\"]')"
                    ".parentElement.id || 'root'")
    with sync_playwright() as playwright:
        browser = launch(playwright, config)
        try:
            context = browser.new_context(viewport={"width": config.viewport_width,
                                                    "height": config.viewport_height})
            DOMEffects().install(context, config)
            page = context.new_page()
            page.set_content('<dialog id="native">native</dialog>'
                             '<div role="dialog" id="custom">custom</div>')
            page.evaluate("() => document.querySelector('#native').showModal()")
            page.evaluate("() => window.__vouchreelEffects?.move(10, 10)")
            assert page.evaluate(layer_parent) == "native"
            page.evaluate("() => document.querySelector('#native').close()")
            page.evaluate("() => window.__vouchreelEffects?.move(10, 10)")
            assert page.evaluate(layer_parent) == "root"

            # A non-dialog context never receives the overlay (it may clip it).
            config.context_selector = 'div[role="dialog"]'
            custom = browser.new_context(viewport={"width": config.viewport_width,
                                                   "height": config.viewport_height})
            DOMEffects().install(custom, config)
            page = custom.new_page()
            page.set_content('<div role="dialog" id="custom">custom</div>')
            page.evaluate("() => window.__vouchreelEffects?.move(10, 10)")
            assert page.evaluate(layer_parent) == "root"
        finally:
            browser.close()


def test_password_and_hidden_values_are_not_described():
    config = load_project(EXAMPLE)
    with sync_playwright() as playwright:
        browser = launch(playwright, config)
        try:
            page = browser.new_page()
            page.set_content(
                '<input id="pw" type="password" value="hunter2">'
                '<input id="name" type="text" value="Alex">'
                '<div id="hidden" style="display:none">a hidden secret</div>'
            )
            password = describe(page, "#pw", semantics="text")
            assert password["present"] is True and password["visible"] is True
            assert password["value"] is None
            assert "hunter2" not in json.dumps(password)
            assert describe(page, "#name", semantics="text")["value"] == "Alex"
            hidden = describe(page, "#hidden", semantics="text")
            assert hidden["present"] is True and hidden["visible"] is False
            assert hidden["box"] is None and hidden["text"] is None
            assert "a hidden secret" not in json.dumps(hidden)
            # Absent and invalid selectors degrade instead of raising.
            assert describe(page, "#missing")["present"] is False
            assert describe(page, "::not-a-selector::")["present"] is False
        finally:
            browser.close()


@pytest.mark.parametrize("semantics", ["none", "labels", "text"])
def test_sensitive_fields_are_not_described_in_any_mode(semantics):
    config = load_project(EXAMPLE)
    with sync_playwright() as playwright:
        browser = launch(playwright, config)
        try:
            page = browser.new_page()
            page.set_content(
                '<input id="password" type="password" value="pw-secret">'
                '<input id="email" type="email" value="person@example.com">'
                '<input id="phone" type="tel" value="+91 90000 00000">'
                '<input id="api-key" type="text" value="sk-live-token">'
                '<input id="otp" type="text" value="123456">'
                '<input id="task-title" type="text" value="Approve campaign brief">'
                '<div id="hidden-secret" style="display:none">hidden payload</div>'
                f'<div id="long-note">{"word " * 80}</div>'
            )
            captured = []
            for selector in ("#password", "#email", "#phone", "#api-key", "#otp"):
                found = describe(page, selector, semantics=semantics)
                captured.append(json.dumps(found))
                assert found["value"] is None
            serialized = " ".join(captured)
            for secret in ("pw-secret", "person@example.com", "90000 00000",
                           "sk-live-token", "123456"):
                assert secret not in serialized

            ordinary = describe(page, "#task-title", semantics=semantics)
            if semantics == "none":
                # Default remains unchanged: no semantics at all.
                assert ordinary["tag"] is None and ordinary["value"] is None
            else:
                assert ordinary["value"] == "Approve campaign brief"

            hidden = describe(page, "#hidden-secret", semantics=semantics)
            assert hidden["text"] is None
            assert "hidden payload" not in json.dumps(hidden)

            if semantics == "text":
                long_note = describe(page, "#long-note", semantics="text", max_text=20)
                assert long_note["text"] is not None
                assert len(long_note["text"]) <= 20
        finally:
            browser.close()


def test_recorded_urls_are_sanitized_in_events(tmp_path):
    project = load_project(EXAMPLE)
    project.url = (f"{project.url}?access_token=capture-secret"
                   "&api_key=capture-key#capture-fragment")
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="visible", selector="#total")],
    )]
    PlaywrightCapture().capture(project, tmp_path)
    text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    for secret in ("capture-secret", "capture-key", "capture-fragment"):
        assert secret not in text

    events = [json.loads(line) for line in text.splitlines()]
    navigation = next(e for e in events if e["kind"] == "navigation")
    assert navigation["data"]["url"].startswith("file:///")
    assert navigation["data"]["url"].endswith("index.html?<redacted>#<redacted>")
    passed = next(e for e in events if e["kind"] == "step_passed")
    assert passed["data"]["url"].endswith("?<redacted>#<redacted>")
    outcome = next(e for e in events if e["kind"] == "outcome_captured")
    assert outcome["data"]["url"]["before"].endswith("?<redacted>#<redacted>")
    assert outcome["data"]["url"]["after"].endswith("?<redacted>#<redacted>")


def test_url_assertion_expectation_is_sanitized_in_both_events(tmp_path):
    project = load_project(EXAMPLE)
    project.url = (f"{project.url}?access_token=url-assertion-secret"
                   "#assertion-fragment")
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="url", expected=project.url)],
    )]
    PlaywrightCapture().capture(project, tmp_path)
    text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    for secret in ("url-assertion-secret", "assertion-fragment"):
        assert secret not in text

    events = [json.loads(line) for line in text.splitlines()]
    expected = project.url.split("?")[0] + "?<redacted>#<redacted>"
    passed = next(e for e in events if e["kind"] == "assertion_passed")
    assert passed["data"]["assertion"]["kind"] == "url"
    assert passed["data"]["assertion"]["expected"] == expected
    outcome = next(e for e in events if e["kind"] == "outcome_captured")
    assert outcome["data"]["assertions"][0]["kind"] == "url"
    assert outcome["data"]["assertions"][0]["expected"] == expected


def test_capture_emits_capture_meta_and_step_scoped_outcome(tmp_path):
    project = load_project(EXAMPLE)
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
        observe=["#progress"],
    )]
    result = PlaywrightCapture().capture(project, tmp_path)
    events = result.events
    kinds = [event.kind for event in events]

    # capture_meta is the first event after alignment, before navigation.
    assert kinds[0] == "capture_meta"
    meta = events[0]
    assert meta.step is None
    assert meta.data == {"schema": 2, "tool": "vouchreel", "version": "0.1.0",
                         "viewport": {"width": 1600, "height": 900},
                         "context_selector": "dialog:modal"}
    assert kinds.index("capture_meta") < kinds.index("navigation")

    start = next(e for e in events if e.kind == "story_start")
    assertion = next(e for e in events if e.kind == "assertion_passed")
    outcome = next(e for e in events if e.kind == "outcome_captured")
    end = next(e for e in events if e.kind == "story_end")
    assert outcome.step == 1 and assertion.step == 1
    assert start.time <= assertion.time <= outcome.time <= end.time

    # Assertion evaluation is surrounded by its own target descriptor.
    assert assertion.data["target"]["selector"] == "#total"
    assert assertion.data["target"]["present"] is True
    assert assertion.data["target"]["box"]["width"] > 0

    assert outcome.data["target"] == {"before": None, "after": None}
    assert outcome.data["assertions"][0]["index"] == 1
    assert outcome.data["assertions"][0]["selector"] == "#total"
    assert outcome.data["assertions"][0]["after"]["present"] is True
    assert outcome.data["observed"][0]["selector"] == "#progress"
    assert outcome.data["context"]["before"]["selector"] == "dialog:modal"
    assert outcome.data["url"]["before"] == outcome.data["url"]["after"]


def test_capture_semantics_are_off_by_default_and_opt_in(tmp_path):
    project = load_project(EXAMPLE)
    project.workflow = [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
    )]
    result = PlaywrightCapture().capture(project, tmp_path)
    target = next(e for e in result.events if e.kind == "assertion_passed").data["target"]
    # Geometry is always captured; semantics are not.
    assert target["box"] is not None
    assert target["tag"] is None and target["label"] is None
    assert target["text"] is None and target["value"] is None

    project.capture.semantics = "text"
    result = PlaywrightCapture().capture(project, tmp_path / "with-semantics")
    target = next(e for e in result.events if e.kind == "assertion_passed").data["target"]
    assert target["tag"] == "b"
    assert target["text"] == "5"


def test_capture_failure_emits_diagnostics(tmp_path):
    project = load_project(EXAMPLE)
    project.timeout_ms = 1000
    project.workflow = [
        Action(action="wait", pause=0, assertions=[
            Assertion(kind="text", selector="#total", expected="99")
        ])
    ]
    with pytest.raises(AssertionError):
        PlaywrightCapture().capture(project, tmp_path)
    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert events[-1]["kind"] == "step_failed"
    assert events[-1]["step"] == 1
    assert not any(event["kind"] == "step_passed" for event in events)
    assert (tmp_path / "failure.png").exists()


# ---------------------------------------------------------------------------
# DF-06 M02.2: successful-step semantic outcomes
# ---------------------------------------------------------------------------

def test_successful_step_emits_verified_semantic_outcome(tmp_path):
    result = capture_steps(tmp_path, [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
    )])
    assertion = events_of(result, "assertion_passed")[0]
    assert assertion.data["id"] == "step-1-a1"
    assert assertion.data["status"] == "passed"
    assert assertion.data["reason"] == "expectation_met"
    assert isinstance(assertion.data["duration_ms"], (int, float))
    assert assertion.data["duration_ms"] >= 0
    # The pre-existing assertion and target payloads are untouched.
    assert assertion.data["assertion"]["kind"] == "text"
    assert assertion.data["assertion"]["expected"] == "5"
    assert assertion.data["target"]["selector"] == "#total"

    outcome = events_of(result, "outcome_captured")[0]
    assert outcome.data["outcome_id"] == "step-1"
    assert outcome.data["phase"] == "completed"
    assert outcome.data["assertions"][0]["id"] == "step-1-a1"
    assert outcome.data["assertions"][0]["status"] == "passed"

    concluded = events_of(result, "outcome_concluded")
    assert len(concluded) == 1
    data = concluded[0].data
    assert data["step"] == 1
    assert (data["status"], data["reason"]) == ("verified", "all_assertions_passed")
    assert data["assertions"] == [
        {"id": "step-1-a1", "status": "passed", "kind": "text", "selector": "#total"}]
    assert data["verified_claims"] == [
        {"id": "step-1-a1", "kind": "text", "selector": "#total"}]
    assert data["contradictions"] == [] and data["warnings"] == []


def test_multiple_assertions_get_deterministic_ids(tmp_path):
    action = Action(action="wait", pause=0, assertions=[
        Assertion(kind="text", selector="#total", expected="5"),
        Assertion(kind="visible", selector="#progress"),
    ])
    first = capture_steps(tmp_path / "first", [action])
    second = capture_steps(tmp_path / "second", [action])
    ids = [event.data["id"] for event in events_of(first, "assertion_passed")]
    assert ids == ["step-1-a1", "step-1-a2"]
    assert ids == [event.data["id"] for event in events_of(second, "assertion_passed")]

    data = events_of(first, "outcome_concluded")[0].data
    assert data["status"] == "verified"
    assert [record["id"] for record in data["assertions"]] == ids
    assert [claim["id"] for claim in data["verified_claims"]] == ids


def test_step_without_assertions_is_observed(tmp_path):
    result = capture_steps(tmp_path, [Action(action="wait", selector="#total", pause=0)])
    data = events_of(result, "outcome_concluded")[0].data
    assert (data["status"], data["reason"]) == ("observed", "no_assertions")
    assert data["assertions"] == [] and data["verified_claims"] == []
    assert data["unverified_changes"] == []
    assert data["stability"] == {"status": "stable", "changed": []}


def test_changed_descriptor_without_assertion_stays_unverified(tmp_path):
    project = load_project(EXAMPLE)
    project.capture.semantics = "text"
    result = capture_steps(tmp_path, [
        Action(action="type", selector="#search", text="brand", pause=0)
    ], project)
    data = events_of(result, "outcome_concluded")[0].data
    # A descriptor change never manufactures a business-level success.
    assert (data["status"], data["reason"]) == ("observed", "no_assertions")
    assert data["verified_claims"] == []
    assert {"selector": "#search", "field": "value",
            "before": None, "after": "brand"} in data["unverified_changes"]
    assert data["stability"]["status"] == "unstable"


def test_outcome_evidence_is_grounded_and_relative(tmp_path):
    result = capture_steps(tmp_path, [Action(
        action="wait", selector="#total", pause=0, keyframe=True,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
    )])
    captured = events_of(result, "outcome_captured")[0].data
    evidence = events_of(result, "outcome_concluded")[0].data["evidence"]
    assert evidence["observation"] == "outcome_captured"
    assert evidence["url"] == captured["url"]
    assert evidence["assertions"] == ["step-1-a1"]
    assert evidence["keyframe"] == "keyframes/step-01.png"
    assert not Path(evidence["keyframe"]).is_absolute()
    assert (tmp_path / evidence["keyframe"]).exists()


def test_outcome_events_keep_url_secrets_sanitized(tmp_path):
    project = load_project(EXAMPLE)
    project.url = (f"{project.url}?access_token=outcome-secret"
                   "#outcome-fragment")
    result = capture_steps(tmp_path, [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="url", expected=project.url)],
    )], project)
    text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    for secret in ("outcome-secret", "outcome-fragment"):
        assert secret not in text

    passed = events_of(result, "assertion_passed")[0].data
    assert passed["assertion"]["expected"].endswith("?<redacted>#<redacted>")
    concluded = events_of(result, "outcome_concluded")[0].data
    assert concluded["evidence"]["url"]["before"].endswith("?<redacted>#<redacted>")
    assert concluded["evidence"]["url"]["after"].endswith("?<redacted>#<redacted>")


def test_successful_event_ordering_is_preserved(tmp_path):
    result = capture_steps(tmp_path, [Action(
        action="wait", selector="#total", pause=0, keyframe=True,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
    )])
    kinds = [event.kind for event in result.events]
    lifecycle = ["step_started", "story_start", "action_performed", "assertion_passed",
                 "outcome_captured", "outcome_concluded", "story_end", "step_passed"]
    positions = [kinds.index(kind) for kind in lifecycle]
    assert positions == sorted(positions)
    assert kinds.index("outcome_concluded") < kinds.index("step_passed")


def test_exactly_one_conclusion_per_successful_step(tmp_path):
    result = capture_steps(tmp_path, [
        Action(action="wait", selector="#total", pause=0,
               assertions=[Assertion(kind="text", selector="#total", expected="5")]),
        Action(action="wait", selector="#progress", pause=0),
    ])
    concluded = events_of(result, "outcome_concluded")
    assert [event.step for event in concluded] == [1, 2]
    assert [event.data["status"] for event in concluded] == ["verified", "observed"]
    assert len(events_of(result, "step_passed")) == 2
    assert [outcome["step"] for outcome in outcomes_from(result.events)] == [1, 2]


def test_outcome_captured_preserves_existing_fields(tmp_path):
    result = capture_steps(tmp_path, [Action(
        action="wait", pause=0,
        assertions=[Assertion(kind="text", selector="#total", expected="5")],
        observe=["#progress"],
    )])
    data = events_of(result, "outcome_captured")[0].data
    assert {"target", "assertions", "observed", "context", "url",
            "outcome_id", "phase"} <= set(data)
    assert data["target"] == {"before": None, "after": None}
    record = data["assertions"][0]
    assert {"index", "kind", "selector", "expected", "before", "after",
            "id", "status"} <= set(record)
    assert record["index"] == 1 and record["kind"] == "text"
    assert record["selector"] == "#total" and record["expected"] == "5"
    assert record["before"]["selector"] == "#total"
    assert record["after"]["present"] is True
    assert data["observed"][0]["selector"] == "#progress"
    assert data["context"]["before"]["selector"] == "dialog:modal"
    assert data["url"]["before"] == data["url"]["after"]

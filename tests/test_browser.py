from pathlib import Path
import json

import pytest

from demoforge.browser import (
    PlaywrightCapture, check_assertion, describe, explore, framing, launch,
    sync_playwright,
)
from demoforge.config import Action, Assertion, load_project


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "workflow.yaml"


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
    from demoforge.effects import DOMEffects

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
            page.evaluate("() => window.__demoForgeEffects?.move(10, 10)")
            assert page.evaluate(layer_parent) == "native"
            page.evaluate("() => document.querySelector('#native').close()")
            page.evaluate("() => window.__demoForgeEffects?.move(10, 10)")
            assert page.evaluate(layer_parent) == "root"

            # A non-dialog context never receives the overlay (it may clip it).
            config.context_selector = 'div[role="dialog"]'
            custom = browser.new_context(viewport={"width": config.viewport_width,
                                                   "height": config.viewport_height})
            DOMEffects().install(custom, config)
            page = custom.new_page()
            page.set_content('<div role="dialog" id="custom">custom</div>')
            page.evaluate("() => window.__demoForgeEffects?.move(10, 10)")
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
    assert meta.data == {"schema": 2, "tool": "demoforge", "version": "0.1.0",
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

"""DF-06 M1: semantic capture descriptors, privacy bounds and schema compatibility.

Deterministic tests only: no browser, no clock and no FFmpeg. Descriptor
gathering from a real page is covered in ``test_browser.py``.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vouchreel.browser import (
    assertion_expected, assertion_payload, capture_metadata, clip_text, describe,
    descriptor, descriptor_value, sanitize_text, sanitize_url,
    sensitive_autocomplete, sensitive_field, snapshot,
)
from vouchreel.config import Action, Assertion, CaptureOptions, load_project
from vouchreel.events import Event
from vouchreel.interfaces import CaptureResult
from vouchreel.render import scenes_from


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "workflow.yaml"

BOX = {"x": 10.0, "y": 20.0, "width": 30.0, "height": 40.0}


# ---------------------------------------------------------------------------
# Configuration defaults
# ---------------------------------------------------------------------------

def test_semantic_capture_is_disabled_by_default():
    assert CaptureOptions().semantics == "none"
    assert CaptureOptions().max_text == 120
    project = load_project(EXAMPLE)
    assert project.capture.semantics == "none"
    assert project.context_selector == "dialog:modal"
    # The example workflow keeps its existing YAML and behaviour.
    assert Action(action="wait").observe == []


def test_capture_options_validate():
    assert CaptureOptions(semantics="labels", max_text=40).semantics == "labels"
    assert CaptureOptions(semantics="text", max_text=0).max_text == 0
    with pytest.raises(ValidationError):
        CaptureOptions(max_text=-1)
    with pytest.raises(ValidationError):
        CaptureOptions(max_text=1001)
    with pytest.raises(ValidationError):
        CaptureOptions(semantics="everything")


def test_context_selector_and_observe_are_configurable():
    project = load_project(EXAMPLE)
    custom = project.model_copy(update={"context_selector": 'div[role="dialog"]'})
    assert custom.context_selector == 'div[role="dialog"]'
    action = Action.model_validate({"action": "wait", "observe": ["#toast"]})
    assert action.observe == ["#toast"]


# ---------------------------------------------------------------------------
# Descriptor structure and fields
# ---------------------------------------------------------------------------

def test_descriptor_structure_and_fields():
    raw = {"tag": "input", "role": None, "label": "Task name",
           "text": " Approve\n  campaign ", "value": "Approve campaign brief",
           "type": "text", "autocomplete": ""}
    result = descriptor(
        "#task-title", count=1,
        box={"x": 10.004, "y": 20.006, "width": 30.0, "height": 40.0},
        visible=True, raw=raw, semantics="text", max_text=120)
    assert result == {
        "selector": "#task-title", "count": 1, "present": True, "visible": True,
        "box": {"x": 10.0, "y": 20.01, "width": 30.0, "height": 40.0},
        "tag": "input", "role": None, "label": "Task name",
        "text": "Approve campaign", "value": "Approve campaign brief",
    }
    assert list(result) == ["selector", "count", "present", "visible", "box",
                            "tag", "role", "label", "text", "value"]


def test_labels_mode_captures_label_but_not_text():
    raw = {"tag": "div", "role": "status", "label": "Save status",
           "text": "Saved", "value": None, "type": None, "autocomplete": ""}
    labels = descriptor("#status", count=1, box=BOX, visible=True, raw=raw,
                        semantics="labels")
    assert labels["tag"] == "div" and labels["role"] == "status"
    assert labels["label"] == "Save status"
    assert labels["text"] is None
    text = descriptor("#status", count=1, box=BOX, visible=True, raw=raw,
                      semantics="text")
    assert text["text"] == "Saved"


def test_present_and_absent_elements():
    absent = descriptor("#missing")
    assert absent["count"] == 0
    assert absent["present"] is False
    assert absent["visible"] is False
    assert absent["box"] is None
    # Semantics from the first match while count keeps the full match count.
    present = descriptor("#found", count=2, box=BOX, visible=True)
    assert present["count"] == 2
    assert present["present"] is True


def test_visible_versus_hidden_elements():
    raw = {"tag": "div", "role": None, "label": "Hidden label",
           "text": "hidden secret", "value": None, "type": None,
           "autocomplete": ""}
    hidden = descriptor("#hidden", count=1, box=BOX, visible=False, raw=raw,
                        semantics="text")
    assert hidden["present"] is True
    assert hidden["visible"] is False
    assert hidden["box"] is None
    assert hidden["tag"] == "div"
    # Hidden text, labels and values are never captured.
    assert hidden["label"] is None
    assert hidden["text"] is None
    assert hidden["value"] is None
    visible = descriptor("#visible", count=1, box=BOX, visible=True)
    assert visible["visible"] is True
    assert visible["box"] == BOX


def test_bounding_box_is_captured_and_rounded():
    result = descriptor("#b", count=1, visible=True,
                        box={"x": 10.126, "y": 0.004, "width": 0.5, "height": 99.999})
    assert result["box"] == {"x": 10.13, "y": 0.0, "width": 0.5, "height": 100.0}


# ---------------------------------------------------------------------------
# Text limits and privacy
# ---------------------------------------------------------------------------

def test_text_is_collapsed_and_truncated():
    raw = {"tag": "p", "text": "word " * 50}
    result = descriptor("#p", count=1, box=BOX, visible=True, raw=raw,
                        semantics="text", max_text=10)
    assert result["text"] == "word word"
    assert len(result["text"]) <= 10
    assert clip_text("  a\n b  ", 120) == "a b"
    assert clip_text("abcdef", 3) == "abc"
    assert clip_text("abcdef", 0) is None
    assert clip_text("   ", 10) is None
    assert clip_text(None, 10) is None


def test_password_values_are_never_captured():
    raw = {"tag": "input", "type": "password", "value": "hunter2",
           "label": "Password", "text": "", "role": None, "autocomplete": ""}
    result = descriptor("#password", count=1, box=BOX, visible=True, raw=raw,
                        semantics="text")
    assert result["value"] is None
    assert "hunter2" not in json.dumps(result)


def test_password_like_autocomplete_is_masked():
    for autocomplete in ("current-password", "new-password", "one-time-code",
                         "cc-number", "cc-csc", "cc-exp"):
        assert sensitive_autocomplete(autocomplete)
        assert descriptor_value({"tag": "input", "type": "text", "value": "secret",
                                 "autocomplete": autocomplete}) is None
    assert not sensitive_autocomplete("name")
    assert descriptor_value({"tag": "input", "type": "text", "value": "Alex",
                             "autocomplete": "name"}) == "Alex"


def test_sensitive_input_values_are_not_captured_by_default():
    raw = {"tag": "input", "type": "text", "value": "Kailash",
           "label": "Owner", "text": "", "role": None, "autocomplete": ""}
    result = descriptor("#owner", count=1, box=BOX, visible=True, raw=raw,
                        semantics="none")
    assert result["value"] is None
    assert result["label"] is None


def test_values_are_limited_to_form_controls():
    assert descriptor_value({"tag": "div", "value": "not a form value"}) is None
    assert descriptor_value({"tag": "button", "value": "click"}) is None
    assert descriptor_value({"tag": "select", "value": "In progress"}) == "In progress"
    assert descriptor_value({"tag": "textarea", "value": "notes"}) == "notes"


# ---------------------------------------------------------------------------
# Capture metadata and schema compatibility
# ---------------------------------------------------------------------------

def test_capture_metadata_structure():
    project = load_project(EXAMPLE)
    meta = capture_metadata(project)
    assert meta == {
        "schema": 2, "tool": "vouchreel", "version": "0.1.0",
        "viewport": {"width": 1600, "height": 900},
        "context_selector": "dialog:modal",
    }
    assert list(meta) == ["schema", "tool", "version", "viewport", "context_selector"]


def test_schema2_events_do_not_change_scene_extraction():
    schema1 = [
        Event("navigation", 0.0, None, {"url": "file:///fixture/index.html"}),
        Event("story_start", 0.5, 1, {"caption": "One", "chapter": "A",
                                     "box": {"x": 0, "y": 0, "width": 10, "height": 10},
                                     "zoom": 1.0}),
        Event("story_end", 2.0, 1),
    ]
    schema2 = [
        Event("capture_meta", 0.0, None, {"schema": 2}),
        schema1[0],
        schema1[1],
        Event("assertion_passed", 1.2, 1, {
            "assertion": {"kind": "visible", "selector": "#x", "expected": None},
            "target": descriptor("#x", count=1, box=BOX, visible=True),
        }),
        Event("outcome_captured", 1.5, 1, {
            "target": {"before": None, "after": None},
            "assertions": [], "observed": [],
            "context": {"before": None, "after": None},
            "url": {"before": "file:///fixture/index.html",
                     "after": "file:///fixture/index.html"},
        }),
        schema1[2],
    ]
    footage = Path("fixture.webm")
    assert scenes_from(CaptureResult(footage, schema1, 2.0)) == scenes_from(
        CaptureResult(footage, schema2, 2.0))


def test_semantic_outcome_events_do_not_change_scene_extraction():
    base = [
        Event("navigation", 0.0, None, {"url": "file:///fixture/index.html"}),
        Event("story_start", 0.5, 1, {"caption": "One", "chapter": "A",
                                     "box": {"x": 0, "y": 0, "width": 10, "height": 10},
                                     "zoom": 1.0}),
        Event("story_end", 2.0, 1),
    ]
    enriched = [
        Event("capture_meta", 0.0, None, {"schema": 2}),
        base[0], base[1],
        Event("assertion_passed", 1.2, 1, {
            "id": "step-1-a1", "status": "passed", "reason": "expectation_met",
            "duration_ms": 12.5,
            "assertion": {"kind": "visible", "selector": "#x", "expected": None},
            "target": descriptor("#x", count=1, box=BOX, visible=True),
        }),
        Event("outcome_captured", 1.5, 1, {
            "outcome_id": "step-1", "phase": "completed",
            "target": {"before": None, "after": None},
            "assertions": [], "observed": [],
            "context": {"before": None, "after": None},
            "url": {"before": "file:///fixture/index.html",
                    "after": "file:///fixture/index.html"},
        }),
        Event("outcome_concluded", 1.6, 1, {
            "step": 1, "status": "verified", "reason": "all_assertions_passed",
            "assertions": [], "verified_claims": [], "unverified_changes": [],
            "contradictions": [], "warnings": [],
            "stability": {"status": "unknown", "changed": []},
            "evidence": {"observation": "outcome_captured",
                         "url": {"before": "file:///fixture/index.html",
                                 "after": "file:///fixture/index.html"},
                         "assertions": []},
        }),
        base[2],
        Event("step_passed", 2.1, 1, {"url": "file:///fixture/index.html"}),
    ]
    footage = Path("fixture.webm")
    assert scenes_from(CaptureResult(footage, base, 2.0)) == scenes_from(
        CaptureResult(footage, enriched, 2.0))


# ---------------------------------------------------------------------------
# URL sanitization (DF-06 M1.1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url, expected", [
    # Query-string access tokens and secret parameters.
    ("https://example.com/dashboard?access_token=abc123",
     "https://example.com/dashboard?<redacted>"),
    ("https://example.com/api?api_key=sk-live-123&user=me",
     "https://example.com/api?<redacted>"),
    # Email addresses in query parameters.
    ("https://example.com/?email=someone%40example.com",
     "https://example.com/?<redacted>"),
    # Fragments can carry secrets too.
    ("https://example.com/#section-2", "https://example.com/#<redacted>"),
    ("https://example.com/report#token=abc", "https://example.com/report#<redacted>"),
    # No query or fragment: unchanged.
    ("https://example.com/plain/path", "https://example.com/plain/path"),
    # Relative URLs.
    ("relative/page.html?token=abc", "relative/page.html?<redacted>"),
    ("../index.html", "../index.html"),
    ("?token=abc", "?<redacted>"),
    # Local file URLs.
    ("file:///C:/work/index.html?secret=1#frag",
     "file:///C:/work/index.html?<redacted>#<redacted>"),
    ("file:///C:/work/index.html", "file:///C:/work/index.html"),
    # Credentials in user-info never survive.
    ("https://user:pass@example.com/private", "https://example.com/private"),
    ("http://user@example.com:8080/path?q=1", "http://example.com:8080/path?<redacted>"),
    # Malformed and unusual URLs degrade safely.
    ("not a url at all", "not a url at all"),
    ("http://[::1", "http://[::1"),
    ("http://[::1/path?token=secret", "http://[::1/path?<redacted>"),
    ("data:text/plain,secret", "data:<redacted>"),
    ("javascript:alert('secret')", "javascript:<redacted>"),
    ("mailto:someone@example.com", "mailto:<redacted>"),
    ("", ""),
])
def test_sanitize_url(url, expected):
    assert sanitize_url(url) == expected


def test_sanitize_url_handles_none():
    assert sanitize_url(None) is None


def test_sanitize_text_redacts_embedded_urls():
    text = "Timeout at https://example.com/x?token=abc while loading"
    assert sanitize_text(text) == "Timeout at https://example.com/x?<redacted> while loading"
    assert sanitize_text("no links here") == "no links here"
    assert sanitize_text(None) is None


class EmptyLocator:
    def count(self):
        return 0


class UrlOnlyPage:
    url = "https://example.com/start?token=secret#frag"

    def locator(self, selector):
        return EmptyLocator()


def test_snapshot_sanitizes_observed_urls():
    result = snapshot(UrlOnlyPage(), Action(action="wait"), load_project(EXAMPLE))
    assert result["url"] == "https://example.com/start?<redacted>#<redacted>"
    assert result["target"] is None
    assert result["assertions"] == [] and result["observed"] == []
    assert result["context"]["present"] is False


def test_assertion_payload_sanitizes_url_expectations():
    url = Assertion(kind="url", expected="https://example.com/?token=abc#frag")
    assert assertion_expected(url) == "https://example.com/?<redacted>#<redacted>"
    assert assertion_payload(url)["expected"] == "https://example.com/?<redacted>#<redacted>"
    text = Assertion(kind="text", selector="#x", expected="hello")
    assert assertion_expected(text) == "hello"
    assert assertion_payload(text)["expected"] == "hello"


# ---------------------------------------------------------------------------
# Sensitive-field classification (DF-06 M1.1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", [
    {"tag": "input", "type": "password", "value": "pw"},
    {"tag": "input", "type": "email", "value": "someone@example.com"},
    {"tag": "input", "type": "tel", "value": "+91 90000 00000"},
    {"tag": "input", "type": "text", "id": "api-key", "value": "sk-live"},
    {"tag": "input", "type": "text", "name": "access_token", "value": "token"},
    {"tag": "input", "type": "text", "id": "apiKey", "value": "sk-live"},
    {"tag": "input", "type": "text", "id": "otp", "value": "123456"},
    {"tag": "input", "type": "text", "label": "One-time code", "value": "123456"},
    {"tag": "input", "type": "text", "id": "card-number", "value": "4111"},
    {"tag": "input", "type": "text", "placeholder": "Phone number", "value": "1"},
    {"tag": "input", "type": "text", "autocomplete": "current-password", "value": "x"},
    {"tag": "input", "type": "text", "id": "session-id", "value": "x"},
])
def test_sensitive_fields_are_classified(raw):
    assert sensitive_field(raw) is True
    assert descriptor_value(raw) is None


@pytest.mark.parametrize("raw, expected", [
    ({"tag": "input", "type": "text", "id": "task-title", "value": "Approve brief"},
     "Approve brief"),
    ({"tag": "input", "type": "search", "id": "search", "value": "brand"}, "brand"),
    ({"tag": "select", "id": "task-owner", "value": "Alex Lee"}, "Alex Lee"),
    ({"tag": "textarea", "id": "notes", "value": "hello"}, "hello"),
    ({"tag": "input", "type": "text", "id": "author", "value": "Maya"}, "Maya"),
])
def test_ordinary_fields_keep_their_values(raw, expected):
    assert sensitive_field(raw) is False
    assert descriptor_value(raw) == expected


def test_sensitive_fields_do_not_capture_text():
    raw = {"tag": "div", "id": "api-key", "label": "API key",
           "text": "sk-live-123", "value": None}
    result = descriptor("#api-key", count=1, box=BOX, visible=True, raw=raw,
                        semantics="text")
    assert result["text"] is None
    assert result["value"] is None
    assert result["label"] == "API key"
    ordinary = descriptor("#note", count=1, box=BOX, visible=True,
                          raw={"tag": "div", "id": "note", "text": "hello"},
                          semantics="text")
    assert ordinary["text"] == "hello"


# ---------------------------------------------------------------------------
# Failure safety
# ---------------------------------------------------------------------------

class ExplodingPage:
    url = "about:blank"

    def locator(self, selector):
        raise RuntimeError("boom")


def test_describe_never_raises_into_the_step():
    result = describe(ExplodingPage(), "#target", semantics="text")
    assert result["selector"] == "#target"
    assert result["count"] == 0
    assert result["present"] is False

from pathlib import Path
import json

import pytest

from demoforge.browser import PlaywrightCapture, check_assertion, explore, framing, launch, sync_playwright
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

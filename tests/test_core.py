from pathlib import Path
import json

import pytest
from pydantic import ValidationError

from demoforge.config import Action, Assertion, load_project
from demoforge.events import Event, EventLog
from demoforge.interfaces import CaptureResult
from demoforge.render import export_subtitles, scenes_from, timestamp, zoom_expressions


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "workflow.yaml"


def test_example_configuration():
    config = load_project(EXAMPLE)
    assert config.url.startswith("file:///")
    assert config.branding.name == "Relay"
    assert len(config.workflow) == 11


@pytest.mark.parametrize("data", [
    {"action": "click"},
    {"action": "type", "selector": "#name"},
    {"action": "wait", "pause": -1},
    {"action": "wait", "zoom": 2},
    {"action": "wait", "typo": True},
])
def test_invalid_actions(data):
    with pytest.raises(ValidationError):
        Action.model_validate(data)


def test_assertion_requires_expected():
    with pytest.raises(ValidationError):
        Assertion(kind="text", selector="#label")


def test_event_log(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    log.emit("step_started", 1, action="click")
    log.emit("step_failed", 1, error="Timeout")
    lines = [json.loads(line) for line in log.path.read_text().splitlines()]
    assert lines[1]["data"]["error"] == "Timeout"
    assert lines[1]["time"] >= lines[0]["time"]


def test_scene_subtitle_and_zoom(tmp_path):
    config = load_project(EXAMPLE)
    capture = CaptureResult(tmp_path / "footage.webm", [
        Event("story_start", 0.5, 1, {"caption": "Feature benefit", "chapter": "FEATURE",
              "box": {"x": 200, "y": 300, "width": 100, "height": 50}, "zoom": 1.2}),
        Event("story_end", 5.0, 1),
    ], 5.0)
    scenes = scenes_from(capture)
    export_subtitles(config, scenes, tmp_path)
    assert "00:00:06,500 --> 00:00:11,000" in (tmp_path / "walkthrough.srt").read_text()
    assert "Feature benefit" in (tmp_path / "captions.ass").read_text()
    assert "between(on,15.00,150.00)" in zoom_expressions(config, scenes)[0]
    assert "max(0,min" in zoom_expressions(config, scenes)[1]


def test_timestamp_carries_rounding():
    assert timestamp(59.9999) == "00:01:00,000"

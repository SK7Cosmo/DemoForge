from pathlib import Path
import json

import pytest
from pydantic import ValidationError

from vouchreel.config import Action, Assertion, Card, Visuals, load_project
from vouchreel.events import Event, EventLog, read_events
from vouchreel.interfaces import CaptureResult
from vouchreel.render import (
    HOLD_LIMIT, Scene, camera_keyframes, contains, crop_rect, diagnose, effective_zoom,
    export_subtitles, fit_zoom, framing_box, hold_scenes, layout, make_card, parse_duration,
    plan_captions, scenes_from, timestamp, zoom_expressions,
)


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


def test_visual_defaults_and_validation():
    config = load_project(EXAMPLE)
    assert config.visuals.camera_margin == 0.08
    assert config.visuals.camera_min_ratio == 0.32
    assert config.visuals.caption_max_lines == 2
    with pytest.raises(ValidationError):
        Visuals(camera_margin=-0.1)
    with pytest.raises(ValidationError):
        Visuals(caption_max_lines=0)


def test_event_log(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    log.emit("step_started", 1, action="click")
    log.emit("step_failed", 1, error="Timeout")
    lines = [json.loads(line) for line in log.path.read_text().splitlines()]
    assert lines[1]["data"]["error"] == "Timeout"
    assert lines[1]["time"] >= lines[0]["time"]


def test_event_clock_aligns_to_recording_origin(tmp_path):
    import time
    log = EventLog(tmp_path / "events.jsonl")
    time.sleep(0.03)
    log.emit("early")
    log.align()
    aligned = log.emit("aligned")
    assert aligned.time < 0.02


def test_read_events_round_trips_jsonl(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    log.emit("step_started", 1, action="click", selector="#save")
    log.emit("assertion_passed", 1,
             assertion={"kind": "visible", "selector": "#save", "expected": None},
             target={"selector": "#save", "count": 1, "present": True, "visible": True,
                     "box": {"x": 1.5, "y": 2.0, "width": 3.0, "height": 4.0},
                     "tag": "button", "role": None, "label": None, "text": None,
                     "value": None})
    log.emit("step_passed", 1, url="file:///fixture/index.html")
    assert read_events(tmp_path / "events.jsonl") == log.events


def test_read_events_preserves_unicode(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    caption = "Crème brûlée – 日本語 – 🚀"
    log.emit("story_start", 1, caption=caption)
    text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    # The log is written with ensure_ascii=False, so the text survives verbatim.
    assert caption in text
    assert read_events(tmp_path / "events.jsonl") == log.events
    assert read_events(tmp_path / "events.jsonl")[0].data["caption"] == caption


def test_read_events_preserves_multiple_event_order(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    kinds = ["first", "second", "third", "fourth"]
    for kind in kinds:
        log.emit(kind)
    assert [event.kind for event in read_events(log.path)] == kinds


def test_read_events_rejects_malformed_jsonl(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text('{"kind": "ok", "time": 0.0, "step": null, "data": {}}\n'
                    '{"kind": broken\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"events\.jsonl:2: malformed event JSON"):
        read_events(path)


def test_read_events_rejects_malformed_envelopes(tmp_path):
    path = tmp_path / "events.jsonl"
    for line in ('[1, 2]\n', '{"time": 0.0}\n', '{"kind": "", "time": 0.0}\n',
                 '{"kind": "x", "time": "soon"}\n',
                 '{"kind": "x", "time": 0.0, "step": "one"}\n',
                 '{"kind": "x", "time": 0.0, "data": []}\n'):
        path.write_text(line, encoding="utf-8")
        with pytest.raises(ValueError):
            read_events(path)


def test_read_events_empty_file(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text("", encoding="utf-8")
    assert read_events(path) == []
    path.write_text("\n\n", encoding="utf-8")
    assert read_events(path) == []


def test_scene_subtitle_and_zoom(tmp_path):
    config = load_project(EXAMPLE)
    capture = CaptureResult(tmp_path / "footage.webm", [
        Event("story_start", 0.5, 1, {"caption": "Feature benefit", "chapter": "FEATURE",
              "box": {"x": 200, "y": 300, "width": 100, "height": 50}, "zoom": 1.2}),
        Event("story_end", 5.0, 1),
    ], 5.0)
    scenes = scenes_from(capture)
    plans = export_subtitles(config, scenes, tmp_path)
    assert "00:00:06,500 --> 00:00:11,000" in (tmp_path / "walkthrough.srt").read_text()
    assert "Feature benefit" in (tmp_path / "captions.ass").read_text()
    assert plans[0].caption_lines == 1
    zoom, x, y = zoom_expressions(config, scenes)
    # The zoom eases in, holds and eases back out around the scene.
    assert "between(on,15.00,34.50)" in zoom
    assert "cos(PI" in zoom
    assert "max(0,min" in x and "max(0,min" in y


def test_timestamp_carries_rounding():
    assert timestamp(59.9999) == "00:01:00,000"


def test_camera_zoom_is_limited_for_wide_target():
    config = load_project(EXAMPLE)
    scene = Scene(0.0, 2.0, box={"x": 100, "y": 300, "width": 1400, "height": 200}, zoom=1.6)
    frame = framing_box(config, scene.box)
    assert frame["width"] <= config.viewport_width
    assert fit_zoom(config, frame) < 1.6
    assert effective_zoom(config, scene) == pytest.approx(fit_zoom(config, frame))
    assert contains(crop_rect(config, frame, effective_zoom(config, scene)), frame)


def test_camera_minimum_framing_for_small_target():
    config = load_project(EXAMPLE)
    scene = Scene(0.0, 2.0, box={"x": 800, "y": 450, "width": 20, "height": 12}, zoom=1.6)
    frame = framing_box(config, scene.box)
    assert frame["width"] >= config.visuals.camera_min_ratio * config.viewport_width
    assert frame["height"] >= config.visuals.camera_min_ratio * config.viewport_height
    assert contains(crop_rect(config, frame, effective_zoom(config, scene)), scene.box)


def test_camera_frame_stays_inside_viewport():
    config = load_project(EXAMPLE)
    for box in [{"x": -5, "y": 880, "width": 30, "height": 30},
                {"x": 1570, "y": -10, "width": 40, "height": 20},
                {"x": 0, "y": 0, "width": 1600, "height": 900}]:
        frame = framing_box(config, box)
        assert frame["x"] >= 0 and frame["y"] >= 0
        assert frame["x"] + frame["width"] <= config.viewport_width
        assert frame["y"] + frame["height"] <= config.viewport_height


def test_camera_holds_zoom_between_adjacent_scenes():
    config = load_project(EXAMPLE)
    scenes = [
        Scene(0.0, 2.0, box={"x": 200, "y": 200, "width": 100, "height": 40}, zoom=1.3),
        Scene(2.0, 4.0, box={"x": 900, "y": 500, "width": 100, "height": 40}, zoom=1.5),
    ]
    zoom, _, _ = camera_keyframes(config, scenes)
    segments = list(zip(zoom, zoom[1:]))
    assert any(start[0] <= config.visuals.transition + 1e-6 and end[0] >= 2.0 - 1e-6
               and start[1] == pytest.approx(1.3) and end[1] == pytest.approx(1.3)
               for start, end in segments)


def test_camera_returns_to_full_frame_after_last_scene():
    config = load_project(EXAMPLE)
    scenes = [Scene(0.0, 2.0, box={"x": 200, "y": 200, "width": 100, "height": 40}, zoom=1.3)]
    zoom, _, _ = camera_keyframes(config, scenes)
    assert zoom[-1][0] == pytest.approx(2.0 + config.visuals.transition)
    assert zoom[-1][1] == pytest.approx(1.0)


def test_captions_hold_through_short_gaps():
    scenes = [Scene(0.0, 2.0, caption="one"), Scene(2.2, 4.0, caption="two")]
    held = hold_scenes(scenes)
    assert held[0].end == pytest.approx(2.2)
    assert held[1].end == pytest.approx(4.0)


def test_caption_hold_is_capped_for_long_gaps():
    scenes = [Scene(0.0, 2.0, caption="one"), Scene(8.0, 9.0, caption="two")]
    held = hold_scenes(scenes)
    assert held[0].end == pytest.approx(2.0 + HOLD_LIMIT)


@pytest.mark.parametrize("viewport", [(1600, 900), (1280, 720), (1920, 1080), (800, 450)])
def test_layout_reserves_caption_band(viewport):
    config = load_project(EXAMPLE)
    config.viewport_width, config.viewport_height = viewport
    info = layout(config)
    assert info.band_height >= 160
    assert info.width % 2 == 0 and info.height % 2 == 0
    assert info.width <= 1680 and info.height <= 900


def test_long_caption_shrinks_and_overflow_is_reported():
    config = load_project(EXAMPLE)
    short = plan_captions(config, [Scene(0, 3, caption="Short caption.")])[0]
    long = plan_captions(config, [Scene(0, 3, caption=("A very long caption " * 30).strip())])[0]
    assert short.caption_size >= long.caption_size
    assert long.overflow
    assert long.caption_lines > config.visuals.caption_max_lines


def test_caption_wraps_within_configured_lines():
    config = load_project(EXAMPLE)
    plan = plan_captions(config, [Scene(
        0, 3, caption="Capture important work in the shared launch plan before it gets lost.")])[0]
    assert plan.caption_lines <= config.visuals.caption_max_lines
    assert not plan.overflow


def test_parse_duration():
    assert parse_duration("Duration: 00:01:05.12, start: 0.000000") == pytest.approx(65.12)
    assert parse_duration("no duration here") is None


def test_card_text_shrinks_to_fit(tmp_path):
    config = load_project(EXAMPLE)
    card = Card(
        title=("Bring every deliverable, owner and deadline into one shared launch plan "
               "so the whole team can see what matters next. ") * 2,
        subtitle="A clearer view of the work that matters.",
        duration=2,
    )
    report = make_card(card, config.branding, tmp_path / "card.png")
    assert report["overflow"] is False
    assert report["title_size"] < 88
    assert report["bottom"] <= 900


def test_card_overflow_is_flagged(tmp_path):
    config = load_project(EXAMPLE)
    card = Card(title="Overflow " * 60, subtitle="Detail " * 80, duration=2)
    report = make_card(card, config.branding, tmp_path / "card.png")
    assert report["overflow"] is True


def test_diagnostics_flag_short_reading_time(tmp_path):
    config = load_project(EXAMPLE)
    scenes = [Scene(0.0, 1.0, caption="A caption with many words that cannot be read in one second.")]
    plans = export_subtitles(config, scenes, tmp_path)
    capture = CaptureResult(tmp_path / "footage.webm", [], 1.0)
    report = diagnose(config, scenes, capture, plans, {})
    assert any("reading pace" in warning for warning in report["warnings"])
    assert report["summary"]["warnings"] >= 1

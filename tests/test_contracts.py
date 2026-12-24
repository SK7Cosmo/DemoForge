"""Golden contracts for the existing Vouchreel rendering behaviour (DF-06 M0).

These tests freeze the current implementation so later DF-06 milestones can
prove that default output is unchanged. Goldens are readable strings stored in
this file, never generated files.

Determinism notes:
- No browser and no FFmpeg are used.
- Captions and chapters are short enough to stay on one line at the maximum
  font size, so the ASS golden does not depend on installed font metrics.
  Font-dependent fitting of wrapped captions stays covered by the qualitative
  tests in ``test_core.py``.
- Every fixture is constructed explicitly; no clock, disk or network input
  (the one clock-dependent test freezes ``time.monotonic``).
"""

import json
from pathlib import Path

from vouchreel.config import Action, Branding, Card, Project, Visuals
from vouchreel.events import Event, EventLog
from vouchreel.interfaces import CaptureResult
from vouchreel.render import (
    FPS, HEIGHT, HOLD_LIMIT, READING_BASE_SECONDS, READING_SECONDS_PER_WORD, WIDTH,
    Scene, camera_keyframes, diagnose, export_subtitles, framing_box, hold_scenes,
    scenes_from, timestamp, zoom_expressions,
)


# ---------------------------------------------------------------------------
# Golden values recorded from the current implementation (HEAD 0df562e)
# ---------------------------------------------------------------------------

HELD_INTERVALS = [(0.0, 4.75), (5.5, 8.5), (8.5, 12.5), (12.5, 16.0)]

ZOOM_POINTS = [
    (0.0, 1.0),
    (0.65, 1.0),
    (5.5, 1.0),
    (6.15, 1.4),
    (8.5, 1.4),
    (9.15, 1.25),
    (12.5, 1.25),
    (13.15, 1.0362694300518134),
    (16.0, 1.0362694300518134),
    (16.65, 1.0),
]

X_POINTS = [
    (0.0, 800.0),
    (0.65, 800.0),
    (5.5, 800.0),
    (6.15, 940.0),
    (8.5, 940.0),
    (9.15, 1272.0),
    (12.5, 1272.0),
    (13.15, 800.0),
]

Y_POINTS = [
    (0.0, 450.0),
    (0.65, 450.0),
    (5.5, 450.0),
    (6.15, 520.0),
    (8.5, 520.0),
    (9.15, 360.0),
    (12.5, 360.0),
    (13.15, 400.0),
]

ZOOM_EXPRESSION = (
    "if(between(on,0.00,19.50),1.00000"
    ",if(between(on,19.50,165.00),1.00000"
    ",if(between(on,165.00,184.50),(1.00000+(0.40000)*(0.5-0.5*cos(PI*max(0,min(1,(on-165.00)/19.50)))))"
    ",if(between(on,184.50,255.00),1.40000"
    ",if(between(on,255.00,274.50),(1.40000+(-0.15000)*(0.5-0.5*cos(PI*max(0,min(1,(on-255.00)/19.50)))))"
    ",if(between(on,274.50,375.00),1.25000"
    ",if(between(on,375.00,394.50),(1.25000+(-0.21373)*(0.5-0.5*cos(PI*max(0,min(1,(on-375.00)/19.50)))))"
    ",if(between(on,394.50,480.00),1.03627"
    ",if(between(on,480.00,499.50),(1.03627+(-0.03627)*(0.5-0.5*cos(PI*max(0,min(1,(on-480.00)/19.50))))),1.00000)))))))))"
)

X_EXPRESSION = (
    "max(0,min(iw-iw/zoom,(if(between(on,0.00,19.50),800.00000"
    ",if(between(on,19.50,165.00),800.00000"
    ",if(between(on,165.00,184.50),(800.00000+(140.00000)*(0.5-0.5*cos(PI*max(0,min(1,(on-165.00)/19.50)))))"
    ",if(between(on,184.50,255.00),940.00000"
    ",if(between(on,255.00,274.50),(940.00000+(332.00000)*(0.5-0.5*cos(PI*max(0,min(1,(on-255.00)/19.50)))))"
    ",if(between(on,274.50,375.00),1272.00000"
    ",if(between(on,375.00,394.50),(1272.00000+(-472.00000)*(0.5-0.5*cos(PI*max(0,min(1,(on-375.00)/19.50))))),800.00000))))))))-iw/(2*zoom)))"
)

Y_EXPRESSION = (
    "max(0,min(ih-ih/zoom,(if(between(on,0.00,19.50),450.00000"
    ",if(between(on,19.50,165.00),450.00000"
    ",if(between(on,165.00,184.50),(450.00000+(70.00000)*(0.5-0.5*cos(PI*max(0,min(1,(on-165.00)/19.50)))))"
    ",if(between(on,184.50,255.00),520.00000"
    ",if(between(on,255.00,274.50),(520.00000+(-160.00000)*(0.5-0.5*cos(PI*max(0,min(1,(on-255.00)/19.50)))))"
    ",if(between(on,274.50,375.00),360.00000"
    ",if(between(on,375.00,394.50),(360.00000+(40.00000)*(0.5-0.5*cos(PI*max(0,min(1,(on-375.00)/19.50))))),400.00000))))))))-ih/(2*zoom)))"
)

CAPTIONS_ASS = r"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Chapter,Arial,24,&H00A4D640,&H00A4D640,&H002B1C10,&H002B1C10,-1,0,0,0,100,100,1,0,1,0,0,2,120,120,120,1
Style: Caption,Arial,32,&H00FFFFFF,&H00FFFFFF,&H002B1C10,&H002B1C10,0,0,0,0,100,100,0,0,1,0,0,2,120,120,26,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,00:00:00.00,00:00:04.75,Chapter,,0,0,72,,{\fs24}THE CHALLENGE
Dialogue: 0,00:00:00.00,00:00:04.75,Caption,,0,0,26,,{\fs32}Open the launch plan.
Dialogue: 0,00:00:05.50,00:00:08.50,Chapter,,0,0,72,,{\fs24}A SHARED VIEW
Dialogue: 0,00:00:05.50,00:00:08.50,Caption,,0,0,26,,{\fs32}Focus the shared metric.
Dialogue: 0,00:00:08.50,00:00:12.50,Chapter,,0,0,72,,{\fs24}CREATE A DELIVERABLE
Dialogue: 0,00:00:08.50,00:00:12.50,Caption,,0,0,26,,{\fs32}Save the deliverable.
Dialogue: 0,00:00:12.50,00:00:16.00,Chapter,,0,0,72,,{\fs24}THE WHOLE PICTURE
Dialogue: 0,00:00:12.50,00:00:16.00,Caption,,0,0,26,,{\fs32}Review the whole plan.
"""

WALKTHROUGH_SRT = """\
1
00:00:02,000 --> 00:00:06,750
Open the launch plan.

2
00:00:07,500 --> 00:00:10,500
Focus the shared metric.

3
00:00:10,500 --> 00:00:14,500
Save the deliverable.

4
00:00:14,500 --> 00:00:18,000
Review the whole plan.
"""

# (step, chapter, chapter_size, chapter_margin, caption, caption_size,
#  caption_lines, caption_height, overflow). Caption width is font-dependent
# and deliberately not frozen.
CAPTION_PLANS = [
    (1, "THE CHALLENGE", 24, 72, "Open the launch plan.", 32, 1, 38.4, False),
    (2, "A SHARED VIEW", 24, 72, "Focus the shared metric.", 32, 1, 38.4, False),
    (3, "CREATE A DELIVERABLE", 24, 72, "Save the deliverable.", 32, 1, 38.4, False),
    (4, "THE WHOLE PICTURE", 24, 72, "Review the whole plan.", 32, 1, 38.4, False),
]

FRAMED_TARGETS = [
    {"x": 482.0, "y": 240.0, "width": 656.0, "height": 432.0},
    {"x": 28.0, "y": 184.0, "width": 1544.0, "height": 432.0},
    {"x": 0, "y": 468.0, "width": 656.0, "height": 432.0},
    {"x": 0.0, "y": 0.0, "width": 1600, "height": 900},
]

REPORT_KEYS = {"viewport", "composition", "story_seconds", "capture_seconds",
               "idle_seconds", "cards", "scenes", "warnings", "notes", "summary"}
REPORT_SCENE_KEYS = {"step", "start", "end", "duration", "camera", "caption"}
REPORT_CAMERA_KEYS = {"requested_zoom", "effective_zoom", "frame", "crop",
                      "frame_visible", "target_visible"}
REPORT_CAPTION_KEYS = {"size", "lines", "width", "chapter_size", "overflow"}
REPORT_SUMMARY_KEYS = {"scenes", "zoomed", "camera_limited", "caption_overflow", "warnings"}

REPORT_CAMERAS = [
    {"requested_zoom": 1.0, "effective_zoom": 1.0,
     "frame": {"x": 0.0, "y": 14.0, "width": 656.0, "height": 432.0},
     "crop": {"x": 0.0, "y": 0.0, "width": 1600.0, "height": 900.0},
     "frame_visible": True, "target_visible": True},
    {"requested_zoom": 1.4, "effective_zoom": 1.4,
     "frame": {"x": 612.0, "y": 304.0, "width": 656.0, "height": 432.0},
     "crop": {"x": 368.57, "y": 198.57, "width": 1142.86, "height": 642.86},
     "frame_visible": True, "target_visible": True},
    {"requested_zoom": 1.25, "effective_zoom": 1.25,
     "frame": {"x": 944.0, "y": 144.0, "width": 656.0, "height": 432.0},
     "crop": {"x": 320.0, "y": 0.0, "width": 1280.0, "height": 720.0},
     "frame_visible": True, "target_visible": True},
    {"requested_zoom": 1.6, "effective_zoom": 1.036,
     "frame": {"x": 28.0, "y": 184.0, "width": 1544.0, "height": 432.0},
     "crop": {"x": 28.0, "y": 0.0, "width": 1544.0, "height": 868.5},
     "frame_visible": True, "target_visible": True},
]


# ---------------------------------------------------------------------------
# Synthetic fixtures (DF-06 M0 section E)
# ---------------------------------------------------------------------------

def project_fixture() -> Project:
    """A fixed project configuration representative of the Relay workflow."""
    return Project(
        url="file:///fixture/index.html",
        branding=Branding(name="Contract Fixture"),
        visuals=Visuals(transition=0.65),
        opening=Card(eyebrow="Fixture", title="Opening card",
                     subtitle="Deterministic contract fixture.", duration=2),
        closing=Card(eyebrow="Fixture", title="Closing card",
                     subtitle="Deterministic contract fixture.", duration=2),
        workflow=[Action(action="wait")],
    )


def scenes_fixture() -> list[Scene]:
    """Four scenes exercising hold, zoom, explicit frame and zoom clamping."""
    return [
        Scene(0.0, 4.0, caption="Open the launch plan.", chapter="THE CHALLENGE",
              box={"x": 200.0, "y": 200.0, "width": 160.0, "height": 60.0}, zoom=1.0),
        Scene(5.5, 8.0, caption="Focus the shared metric.", chapter="A SHARED VIEW",
              box={"x": 900.0, "y": 500.0, "width": 80.0, "height": 40.0}, zoom=1.4),
        Scene(8.5, 12.0, caption="Save the deliverable.", chapter="CREATE A DELIVERABLE",
              box={"x": 1200.0, "y": 300.0, "width": 320.0, "height": 120.0},
              zoom=1.25, frame={"x": 1100.0, "y": 250.0, "width": 400.0, "height": 220.0}),
        Scene(12.5, 16.0, caption="Review the whole plan.", chapter="THE WHOLE PICTURE",
              box={"x": 100.0, "y": 300.0, "width": 1400.0, "height": 200.0}, zoom=1.6),
    ]


def held_scenes_fixture() -> list[Scene]:
    return hold_scenes(scenes_fixture())


def capture_fixture(events: list[Event] | None = None,
                    duration: float = 16.5) -> CaptureResult:
    return CaptureResult(Path("fixture.webm"), list(events or []), duration)


def caption_scenes_fixture() -> list[Scene]:
    """Scenes with short captions and chapters for the ASS/SRT golden."""
    return [
        Scene(0.0, 3.0, caption="First caption.", chapter="FIRST CHAPTER"),
        Scene(3.5, 6.0, caption="Second caption.", chapter="SECOND CHAPTER"),
        Scene(6.0, 9.0, caption="Third caption.", chapter="SECOND CHAPTER"),
    ]


def camera_targets_fixture() -> list[dict]:
    """Representative target boxes: small, wide, edge-pinned and full-frame."""
    return [
        {"x": 800.0, "y": 450.0, "width": 20.0, "height": 12.0},
        {"x": 100.0, "y": 300.0, "width": 1400.0, "height": 200.0},
        {"x": -5.0, "y": 880.0, "width": 30.0, "height": 30.0},
        {"x": 0.0, "y": 0.0, "width": 1600.0, "height": 900.0},
    ]


# A representative schema-1 event log: no ``capture_meta``, no DF-06 fields,
# one unknown event kind, one unknown story_start key and one orphan story_end.
SCHEMA1_JSONL = """\
{"kind": "navigation", "time": 0.0, "step": null, "data": {"url": "file:///fixture/index.html"}}
{"kind": "step_started", "time": 0.1, "step": 1, "data": {"action": "click"}}
{"kind": "story_start", "time": 0.2, "step": 1, "data": {"caption": "Open the dialog.", "chapter": "START", "box": {"x": 100, "y": 120, "width": 200, "height": 40}, "zoom": 1.2, "frame": {"x": 80, "y": 100, "width": 260, "height": 100}}}
{"kind": "action_performed", "time": 0.5, "step": 1, "data": {"action": "click"}}
{"kind": "assertion_passed", "time": 0.6, "step": 1, "data": {"assertion": {"kind": "visible", "selector": "#dialog", "expected": null}}}
{"kind": "story_end", "time": 3.2, "step": 1, "data": {}}
{"kind": "step_passed", "time": 3.3, "step": 1, "data": {}}
{"kind": "step_started", "time": 3.4, "step": 2, "data": {"action": "type"}}
{"kind": "story_start", "time": 3.5, "step": 2, "data": {"caption": "Type a title.", "chapter": "TYPE", "box": {"x": 300, "y": 200, "width": 120, "height": 30}, "zoom": 1.0, "future_field": "ignored"}}
{"kind": "story_end", "time": 6.0, "step": 2, "data": {}}
{"kind": "story_end", "time": 6.1, "step": 99, "data": {}}
{"kind": "future_event", "time": 6.2, "step": 2, "data": {"anything": true}}
{"kind": "capture_complete", "time": 6.5, "step": null, "data": {"duration": 6.5}}
"""


def schema1_events() -> list[Event]:
    return [Event(**json.loads(line)) for line in SCHEMA1_JSONL.splitlines()]


class FrozenClock:
    def __init__(self, values: list[float]):
        self._values = iter(values)

    def monotonic(self) -> float:
        return next(self._values)


# ---------------------------------------------------------------------------
# A. Camera expressions
# ---------------------------------------------------------------------------

def test_camera_keyframes_contract():
    zoom, x, y = camera_keyframes(project_fixture(), held_scenes_fixture())
    assert zoom == ZOOM_POINTS
    assert x == X_POINTS
    assert y == Y_POINTS
    # Structure: chronological, starting from the full frame.
    for points in (zoom, x, y):
        assert points == sorted(points)
        assert points[0][0] == 0.0
    assert zoom[0][1] == 1.0 and zoom[-1][1] == 1.0
    # Every scene contributes a hold point at its start.
    for scene in held_scenes_fixture():
        assert any(time == scene.start for time, _ in zoom)


def test_camera_expressions_contract():
    assert zoom_expressions(project_fixture(), held_scenes_fixture()) == (
        ZOOM_EXPRESSION, X_EXPRESSION, Y_EXPRESSION)


def test_camera_target_frames_contract():
    project = project_fixture()
    frames = [framing_box(project, box) for box in camera_targets_fixture()]
    assert frames == FRAMED_TARGETS
    for frame in frames:
        assert frame["x"] >= 0 and frame["y"] >= 0
        assert frame["x"] + frame["width"] <= project.viewport_width
        assert frame["y"] + frame["height"] <= project.viewport_height


# ---------------------------------------------------------------------------
# B. Caption output
# ---------------------------------------------------------------------------

def test_caption_output_contract(tmp_path):
    project = project_fixture()
    scenes = held_scenes_fixture()
    plans = export_subtitles(project, scenes, tmp_path)
    assert (tmp_path / "captions.ass").read_text(encoding="utf-8") == CAPTIONS_ASS
    assert (tmp_path / "walkthrough.srt").read_text(encoding="utf-8") == WALKTHROUGH_SRT
    assert [(plan.step, plan.chapter, plan.chapter_size, plan.chapter_margin,
             plan.caption, plan.caption_size, plan.caption_lines,
             round(plan.caption_height, 3), plan.overflow) for plan in plans] == CAPTION_PLANS
    # Caption timing follows the held scenes; SRT is offset by the opening card.
    assert [(scene.start, scene.end) for scene in scenes] == HELD_INTERVALS
    for plan in plans:
        assert plan.caption_width > 0
        assert plan.chapter_margin == 72


def test_caption_timing_follows_scene_intervals():
    scenes = caption_scenes_fixture()
    assert [(scene.start, scene.end) for scene in hold_scenes(scenes)] == [
        (0.0, 3.5), (3.5, 6.0), (6.0, 9.0)]


# ---------------------------------------------------------------------------
# C. Visual diagnostics
# ---------------------------------------------------------------------------

def visual_report_fixture(tmp_path: Path) -> dict:
    project = project_fixture()
    plans = export_subtitles(project, held_scenes_fixture(), tmp_path)
    cards = {
        "opening": {"title_size": 88, "subtitle_size": 45, "bottom": 700.0, "overflow": False},
        "closing": {"title_size": 88, "subtitle_size": 45, "bottom": 700.0, "overflow": False},
    }
    # The renderer diagnoses the raw scenes against captions planned from the
    # held scenes; replicate that pairing exactly.
    return diagnose(project, scenes_fixture(), capture_fixture(), plans, cards)


def test_visual_report_structure_is_superset(tmp_path):
    report = visual_report_fixture(tmp_path)
    assert report.keys() >= REPORT_KEYS
    assert report["summary"].keys() >= REPORT_SUMMARY_KEYS
    for entry in report["scenes"]:
        assert entry.keys() >= REPORT_SCENE_KEYS
        assert entry["camera"].keys() >= REPORT_CAMERA_KEYS
        assert entry["caption"].keys() >= REPORT_CAPTION_KEYS


def test_visual_report_values_contract(tmp_path):
    report = visual_report_fixture(tmp_path)
    assert report["viewport"] == [1600, 900]
    assert report["composition"] == {"body": [1600, 900], "offset": [160, 12],
                                     "scale": 1.0, "caption_band": 168}
    assert report["story_seconds"] == 16.0
    assert report["capture_seconds"] == 16.5
    assert report["idle_seconds"] == 2.5
    assert report["warnings"] == []
    assert report["notes"] == [
        "Step 2: 1.50s of idle time before this scene.",
        "Step 4: requested zoom 1.60 limited to 1.04 to keep the framed target in view.",
    ]
    assert report["summary"] == {"scenes": 4, "zoomed": 3, "camera_limited": 1,
                                 "caption_overflow": 0, "warnings": 0}
    assert [entry["duration"] for entry in report["scenes"]] == [4.0, 2.5, 3.5, 3.5]
    assert [entry.get("gap") for entry in report["scenes"]] == [None, 1.5, 0.5, 0.5]
    assert [entry["camera"] for entry in report["scenes"]] == REPORT_CAMERAS
    assert [(entry["caption"]["size"], entry["caption"]["lines"],
             entry["caption"]["chapter_size"], entry["caption"]["overflow"])
            for entry in report["scenes"]] == [(32, 1, 24, False)] * 4


# ---------------------------------------------------------------------------
# D. Event compatibility (schema 1)
# ---------------------------------------------------------------------------

def test_schema1_event_fixture_still_extracts_scenes():
    events = schema1_events()
    # The fixture is genuinely schema 1: no version marker exists yet.
    assert not any(event.kind == "capture_meta" for event in events)
    scenes = scenes_from(capture_fixture(events, duration=6.5))
    assert scenes == [
        Scene(0.2, 3.2, caption="Open the dialog.", chapter="START",
              box={"x": 100, "y": 120, "width": 200, "height": 40}, zoom=1.2,
              frame={"x": 80, "y": 100, "width": 260, "height": 100}),
        Scene(3.5, 6.0, caption="Type a title.", chapter="TYPE",
              box={"x": 300, "y": 200, "width": 120, "height": 30}, zoom=1.0, frame=None),
    ]


def test_event_log_jsonl_envelope_contract(tmp_path, monkeypatch):
    monkeypatch.setattr("vouchreel.events.time", FrozenClock([100.0, 100.5, 101.25, 102.0]))
    log = EventLog(tmp_path / "events.jsonl")
    log.emit("step_started", 1, action="click")
    log.align()
    log.emit("aligned")
    assert (tmp_path / "events.jsonl").read_text(encoding="utf-8") == (
        '{"kind": "step_started", "time": 0.5, "step": 1, "data": {"action": "click"}}\n'
        '{"kind": "aligned", "time": 0.75, "step": null, "data": {}}\n'
    )
    assert log.events == [Event("step_started", 0.5, 1, {"action": "click"}),
                          Event("aligned", 0.75)]


# ---------------------------------------------------------------------------
# Default behaviour contract (DF-06 M0 section 4)
# ---------------------------------------------------------------------------

def test_configuration_defaults_are_frozen():
    assert Visuals().model_dump() == {
        "cursor": True, "click_indicator": True, "highlight": True,
        "cursor_duration": 0.65, "transition": 0.5, "camera_margin": 0.08,
        "camera_min_ratio": 0.32, "caption_max_lines": 2,
    }
    assert Action(action="wait").model_dump() == {
        "action": "wait", "selector": None, "text": None, "url": None, "scroll_y": 500,
        "caption": "", "chapter": "", "pause": 3, "zoom": 1.0, "highlight": True,
        "assertions": [], "keyframe": False, "observe": [],
    }
    assert Branding().model_dump() == {
        "name": "Vouchreel", "accent": "#40D6A4", "background": "#101C2B",
        "foreground": "#FFFFFF", "font": "Arial", "font_file": None,
    }
    assert Card(title="Title", subtitle="Subtitle").duration == 5
    project = Project(url="file:///fixture/index.html",
                      opening=Card(title="Open", subtitle="Open"),
                      closing=Card(title="Close", subtitle="Close"),
                      workflow=[Action(action="wait")])
    assert project.model_dump(exclude={"opening", "closing", "workflow"}) == {
        "url": "file:///fixture/index.html", "browser_channel": None, "headless": True,
        "viewport_width": 1600, "viewport_height": 900, "timeout_ms": 10000,
        "branding": Branding().model_dump(), "visuals": Visuals().model_dump(),
        "context_selector": "dialog:modal",
        "capture": {"semantics": "none", "max_text": 120},
    }


def test_render_defaults_are_frozen():
    assert (WIDTH, HEIGHT, FPS) == (1920, 1080, 30)
    assert HOLD_LIMIT == 0.75
    assert READING_BASE_SECONDS == 1.0
    assert READING_SECONDS_PER_WORD == 0.3


def test_hold_and_timestamp_contracts():
    held = hold_scenes(scenes_fixture())
    assert [(scene.start, scene.end) for scene in held] == HELD_INTERVALS
    # A capture-duration limit never shortens a scene below its own end.
    limited = hold_scenes([Scene(0.0, 2.0), Scene(8.0, 9.0)], limit=5.0)
    assert [scene.end for scene in limited] == [2.75, 9.0]
    assert timestamp(0.0) == "00:00:00,000"
    assert timestamp(0.0, ass=True) == "00:00:00.00"
    assert timestamp(59.9999) == "00:01:00,000"
    assert timestamp(59.9999, ass=True) == "00:01:00.00"
    assert timestamp(3661.5, ass=True) == "01:01:01.50"


def test_empty_capture_contract(tmp_path):
    capture = capture_fixture(duration=0.0)
    assert scenes_from(capture) == []
    assert hold_scenes([]) == []
    project = project_fixture()
    assert export_subtitles(project, [], tmp_path) == []
    assert (tmp_path / "walkthrough.srt").read_text(encoding="utf-8") == ""
    assert "Dialogue:" not in (tmp_path / "captions.ass").read_text(encoding="utf-8")
    assert zoom_expressions(project, [])[0] == "1.00000"
    report = diagnose(project, [], capture, [], {})
    assert report["story_seconds"] == 0.0
    assert report["summary"] == {"scenes": 0, "zoomed": 0, "camera_limited": 0,
                                 "caption_overflow": 0, "warnings": 0}


def test_fixtures_and_pure_pipelines_are_deterministic():
    assert project_fixture() == project_fixture()
    assert scenes_fixture() == scenes_fixture()
    assert held_scenes_fixture() == held_scenes_fixture()
    project = project_fixture()
    assert zoom_expressions(project, held_scenes_fixture()) == zoom_expressions(
        project, held_scenes_fixture())

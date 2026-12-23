# DF-06 Implementation Plan

**Phase:** DF-06 Visual Intelligence & Storytelling Refinement
**Branch:** `feature/df-06-visual-intelligence`
**Baseline:** `main` at `0df562e` (merged presentation refinement on top of `v0.1.0`, tag `4ac2c21`)
**Input audit:** `DF06_BASELINE_AUDIT.md`
**Status:** Planning only. Not approved for implementation. No production code was changed to produce this document.

---

## 0. Repository verification

| Check | Result |
| --- | --- |
| Current branch | `feature/df-06-visual-intelligence` |
| HEAD | `0df562e` (same commit as `main`) |
| Working tree | Clean except `DF06_BASELINE_AUDIT.md`, which is untracked |
| Audit document | Present at `DF06_BASELINE_AUDIT.md` (343 lines) |
| Tags | `v0.1.0` at `4ac2c21` |
| Existing work | Preserved. Nothing committed, pushed, stashed or reverted. |

The repository matches the audit's assumptions. The audit notes that this checkout has an empty
`output/` directory, so previously generated Relay videos and reports are not available for
re-verification. This plan therefore uses recorded evidence from `docs/validation.md` and
measurements derived from `examples/workflow.yaml`; every such number is labelled as derived.

---

## 1. Executive summary

DF-06 extends the existing DemoForge pipeline. It does not replace it. The six workstreams add
measurement, semantic outcome data, intra-scene camera motion, outcome-aware framing, pacing and
narrative structure, and a second-application validation. Every new behaviour is opt-in through
configuration; the current Relay output remains the default.

The strategy is:

1. Lock the current behaviour with golden tests before touching it (M0).
2. Measure before improving (M1).
3. Capture outcome semantics without changing the renderer (M2).
4. Build a camera segment model that can express motion, with `hold` as the default (M3).
5. Use outcome data to frame what changed, one target at a time (M4).
6. Use pacing and beats to manage static time without cutting comprehension time (M5, M6).
7. Prove independence on a second local application (M7).
8. Add the end-to-end quality gates (M8).

No new dependency, no LLM/API dependency, no audio, no plugin discovery and no MCP integration
are introduced.

---

## 2. Baseline facts and measurements

### 2.1 Recorded baseline

| Metric | Value | Source |
| --- | --- | --- |
| Workflow steps | 11 | `examples/workflow.yaml` |
| Assertions | 10 | `examples/workflow.yaml` |
| Authored pauses | 54.0 s | Sum of `pause` values in the workflow (derived) |
| Browser capture | 63.531 s | `docs/validation.md` (v0.1.0 baseline) |
| Final video | 77.20 s | `docs/validation.md` (DF-06 presentation refinement) |
| Caption hold currently covering gaps | 1.233 s | `docs/validation.md` |
| Automated tests | 33 passed | `DF06_BASELINE_AUDIT.md` |
| Zoomed scenes | 1 of 11 (step 4, requested 1.40, effective 1.31) | `DF06_BASELINE_AUDIT.md` |

### 2.2 Derived baseline (from the authored workflow and current constants)

These are computed from `examples/workflow.yaml` and the constants in `demoforge/render.py`
(`READING_BASE_SECONDS = 1.0`, `READING_SECONDS_PER_WORD = 0.3`). They are not re-measured because
the generated artifacts are absent from this checkout. M1 replaces them with instrumented values.

| Metric | Baseline | Derivation |
| --- | --- | --- |
| Reading need for all captions | 48.2 s | 11 captions, 10-12 words each |
| Pause excess over reading need (gross positive) | 7.0 s | `Σ max(0, pause − reading_need)` |
| Pause excess (net) | 5.8 s | 54.0 − 48.2 |
| Steps whose authored pause is below reading need | 2 (steps 3 and 8) | Step durations still cover them via cursor and assertion time |
| Highlighted scenes | 10 of 11 | Step 2 sets `highlight: false` |
| Estimated in-page emphasis | ~21.8 s (~34% of capture) | Cursor 0.65 s + highlight 1.4 s per highlighted scene, plus one camera ramp |
| Estimated static time inside scenes | ~41.7 s (~66% of capture) | Capture time minus emphasis; camera motion occurs in only one scene plus the final return |
| Camera motion | ~1.3 s | One 0.65 s entrance ramp (step 4) and one 0.65 s return after the final scene |
| Outcome geometry in the event stream | 0 of 10 assertions | `assertion_passed` logs only the assertion model dump |

The static estimate is conservative: it ignores that the camera is perfectly still for the
remaining 2.6-4.6 s of every typical scene after the highlight fades.

---

## 3. Architecture evolution

### 3.1 Principles

- Extend, do not rewrite. The Playwright capture, event log, configuration, scene generation,
  camera mathematics, FFmpeg composition and visual diagnostics all remain.
- Default-preserving. Every new behaviour is off or `hold` by default. Enabling DF-06 features is
  a configuration decision, not a code change.
- Measure first. Instrumentation lands before any output-changing feature.
- Small, testable seams. Pure functions over plain data; no framework, no plugin system.
- Backward compatibility is a design requirement, not a cleanup task.

### 3.2 Current architecture (summary)

```
YAML -> config.Project -> PlaywrightCapture -> events.jsonl (+ raw WebM)
                                      |
                                      v
                       render.scenes_from -> hold_scenes -> camera_shots
                                      |                    -> camera_keyframes
                                      |                    -> ease_expression -> zoompan
                                      |-> plan_captions -> captions.ass / walkthrough.srt
                                      |-> diagnose -> visual-report.json
                                      v
                       FFmpegRenderer -> body.mp4 -> concat -> walkthrough.mp4 -> validate_output
```

Relevant facts from the audit and code:

- `demoforge/render.py` is 585 lines and mixes layout, typography, camera math, FFmpeg
  expressions, cards, diagnostics and process orchestration.
- `camera_shots()` produces exactly one constant shot per scene. `camera_keyframes()` emits a hold
  at scene start, a cosine ramp, a hold between scenes, and a return to full frame at the end.
- `scenes_from()` uses only `story_start` and `story_end` and copies known `Scene` fields.
- `diagnose()` reports camera crops, caption fit, card fit, idle gaps and reading warnings. It does
  not measure static time inside scenes, motion coverage, emphasis coverage, caption blank
  intervals or outcome visibility.
- `perform()` measures the target before the action only. Assertions log `assertion.model_dump()`.
  There is no post-action geometry, no assertion target geometry and no DOM semantics.

### 3.3 Proposed architecture

```mermaid
flowchart LR
    subgraph Config
        YAML[Project YAML] --> Project[Project model]
        Project --> CaptureCfg[capture options]
        Project --> VisualCfg[motion, outcome, pacing]
        Project --> StepCfg[per-step overrides]
    end

    subgraph Capture["Browser capture (extended, same pipeline)"]
        PW[Playwright session] --> Steps[Action executor]
        Effects[DOM effects overlay] --> PW
        Steps --> Ev[Event stream schema 2]
        Steps --> WebM[Raw WebM]
    end

    subgraph Understand["Scene understanding (new pure layer)"]
        Ev --> Scenes[Scene model]
        Scenes --> Beats[Beat derivation]
        Scenes --> OutcomeSel[Outcome selection]
        Scenes --> Metrics[Visual metrics]
    end

    subgraph Plan["Choreography and pacing (extended renderer)"]
        Scenes --> Camera[Camera segment planner]
        OutcomeSel --> Camera
        Beats --> Camera
        Scenes --> Captions[Caption planner]
        Metrics --> Pacing[Pacing policy]
        Pacing --> Captions
        Camera --> Expr[FFmpeg expressions]
    end

    subgraph Compose["Composition (unchanged)"]
        Expr --> Zoompan[zoompan + pad + ass + fades]
        WebM --> Zoompan
        Captions --> Zoompan
        Zoompan --> MP4[walkthrough.mp4]
        MP4 --> Validate[Decode validation]
    end

    Metrics --> Report[visual-report.json v2]
    Report --> Gate[Advisory gate / review]
```

The composition stage is deliberately unchanged. All DF-06 work happens upstream of the existing
`zoompan`/`ass` filter chain, which consumes the same three expressions and the same ASS file.

### 3.4 Existing versus proposed component responsibilities

| Component | Existing responsibility | Proposed DF-06 responsibility | Change |
| --- | --- | --- | --- |
| `demoforge/config.py` | Strict schema for branding, cards, actions, assertions, visuals, project | Add optional `capture`, `context_selector`, motion/easing/outcome/pacing fields and `Outcome` model | Additive, all defaulted |
| `demoforge/events.py` | `Event` dataclass and append-only JSONL log with monotonic clock and `align()` | Unchanged data shape; document schema 2 and emit `capture_meta` through `EventLog` | No code change beyond constants/docs |
| `demoforge/browser.py` | Launch, explore, actions, assertions, dialog-aware framing, capture orchestration | Add pre/post target and assertion descriptors, `outcome_captured`, `capture_meta`, auto pause, configurable context selector | Extended |
| `demoforge/effects.py` | Shadow-DOM cursor, highlight, ripple; follows native modal | Use configurable context selector for top-layer sync; expose timing constants through options | Small |
| `demoforge/interfaces.py` | `CaptureResult`, `CaptureProvider`, `Renderer`, `BrowserEffects` protocols | Unchanged | None |
| `demoforge/render.py` | Scene extraction, layout, captions, camera math, cards, diagnostics, FFmpeg orchestration | Consume outcome data; plan camera segments; apply pacing/chapter/transition policy; diagnostics v2 | Extended; camera math may move to `demoforge/camera.py` |
| `demoforge/cli.py` | `init`, `validate`, `explore`, `render`, `doctor` | Unchanged commands; report already copies the visual summary | None |
| `tests/` | 33 tests across core and browser | Add contract, metrics, camera numeric, outcome, pacing, schema and FFmpeg-guarded tests | Extended |

### 3.5 Data-flow changes

**Capture path (proposed):**

1. `load_project()` resolves the URL, branding and the new optional blocks. Defaults reproduce
   today's `Project`.
2. `PlaywrightCapture.capture()` creates the output directory and event log, launches Chromium and
   starts the recording context as today.
3. `DOMEffects.install()` receives `context_selector` and passes it into the overlay options.
4. After the first navigation, `log.align()` runs as today. A `capture_meta` event records the
   event schema version, tool version, viewport and context selector.
5. For each step:
   - `step_started`.
   - Target wait, scroll and bounding box (unchanged).
   - Pre-action descriptors are captured in memory for the target, assertion selectors,
     `observe` selectors and context selector. These are best-effort and cannot fail the step.
   - `story_start` with the same payload as today.
   - Cursor movement, highlight and the action (unchanged).
   - `action_performed` (unchanged payload; action name).
   - For each assertion: `check_assertion`, then `assertion_passed` with the existing model dump
     plus a target descriptor (box, visibility, count, and allowlisted semantics).
   - Post-action descriptors are captured again. An `outcome_captured` event records before/after
     state for the target, assertions and observed selectors, plus dialog and URL state.
   - The authored pause (or the auto pause) runs.
   - `story_end`, optional keyframe, `step_passed`.
6. On success `capture_complete`. On failure `step_failed` with the existing screenshot path.
7. The context closes in `finally` and `CaptureResult` is returned unchanged.

**Render path (proposed):**

1. `scenes_from()` pairs `story_start`/`story_end` as today, then enriches each `Scene` by step
   with `action_performed` time and `outcome_captured` descriptors. Unknown events are ignored, so
   schema-1 captures render exactly as today.
2. Beat derivation classifies scenes for policy and diagnostics.
3. Caption planning fits text as today, then the hold policy extends captions to a configured or
   reading-based limit.
4. Outcome selection chooses at most one outcome target per scene according to the documented
   priority and budget.
5. The camera segment planner composes entrance, optional emphasis, optional outcome reframe and
   hold segments into one segment list per axis.
6. Expressions are generated from the segments with the same nested-`if` structure consumed by
   `zoompan`.
7. Diagnostics v2 computes the new metrics from scenes, held scenes and segments.
8. The FFmpeg filter chain, encoding, concatenation and decode validation are unchanged.

### 3.6 Module layout

No package restructuring. The only proposed extraction is moving the camera/framing/easing
functions from `demoforge/render.py` into `demoforge/camera.py` at M3, with re-exports from
`render.py` for compatibility. The justification is in AD-011: the camera model becomes the most
tested pure component and needs an independent numeric mirror. Diagnostics stays in `render.py`
until it exceeds roughly 150 additional lines; then it may be extracted mechanically.

---

## 4. Cross-cutting contracts

### 4.1 Event representation proposal (schema 2)

The JSONL envelope is unchanged: `{"kind": str, "time": float, "step": int|null, "data": dict}`.
Schema 2 is additive.

**Version marker.** The first event after `align()` is:

```json
{
  "kind": "capture_meta",
  "time": 0.0,
  "step": null,
  "data": {
    "schema": 2,
    "tool": "demoforge",
    "version": "0.1.0",
    "viewport": {"width": 1600, "height": 900},
    "context_selector": "dialog:modal"
  }
}
```

Consumers treat a missing `capture_meta` as schema 1. No existing field is renamed or removed.

**Target descriptor.** A small, privacy-bounded record:

```json
{
  "selector": "#total",
  "count": 1,
  "present": true,
  "visible": true,
  "box": {"x": 1180.0, "y": 132.0, "width": 24.0, "height": 22.0},
  "tag": "b",
  "role": null,
  "label": "Total deliverables",
  "text": "6",
  "value": null
}
```

Rules:

- `box` uses Playwright `bounding_box()` coordinates (viewport CSS pixels), rounded to two
  decimals. It is `null` when absent or invisible.
- `tag`, `role`, `label`, `text` and `value` are `null` unless `capture.semantics` enables them.
- `text` is whitespace-collapsed and truncated to `capture.max_text`.
- `value` is only captured for `input`, `select` and `textarea`, and is always `null` for
  `type=password`.
- `count` is the number of matches for the selector; semantics and box come from the first match.

**New and extended events:**

| Event | Change | Payload |
| --- | --- | --- |
| `capture_meta` | New | Schema, versions, viewport, context selector |
| `story_start` | Unchanged | Caption, chapter, box, frame, zoom |
| `action_performed` | Unchanged | Action name |
| `assertion_passed` | Extended | Existing `assertion` dump plus `target` descriptor |
| `outcome_captured` | New | Target before/after, assertion before/after, observed before/after, context before/after, URL before/after |
| `story_end` | Unchanged | Empty |
| `step_started`, `step_passed`, `step_failed`, `navigation`, `capture_complete` | Unchanged | Existing payloads |

`outcome_captured` shape:

```json
{
  "target": {"before": {"...descriptor...": null}, "after": {"...descriptor...": null}},
  "assertions": [
    {"index": 1, "kind": "text", "selector": "#total", "expected": "6",
     "before": {"...descriptor...": null}, "after": {"...descriptor...": null}}
  ],
  "observed": [
    {"selector": "#toast", "before": {"...": null}, "after": {"...": null}}
  ],
  "context": {"before": {"...": null}, "after": {"...": null}},
  "url": {"before": "file:///...", "after": "file:///..."}
}
```

**Compatibility:** Old logs have no new events and no new fields. `scenes_from()` reads only known
scene fields, so schema-1 logs produce identical scenes. Schema-2 consumers must tolerate missing
descriptor keys (use `.get`) and unknown future keys. Descriptors are plain dictionaries, not
classes, so the JSONL is the schema.

### 4.2 Configuration surface

All new fields are optional with defaults that reproduce current behaviour.

```python
class CaptureOptions(StrictModel):
    semantics: Literal["none", "labels", "text"] = "none"
    max_text: int = Field(default=120, ge=0, le=1000)


class Outcome(StrictModel):
    enabled: bool = True
    selector: str | None = None
    zoom: float | None = Field(default=None, ge=1.0, le=1.65)
    delay: float = Field(default=0.4, ge=0, le=3)


class Project(StrictModel):
    # existing fields...
    context_selector: str = "dialog:modal"
    capture: CaptureOptions = Field(default_factory=CaptureOptions)


class Visuals(StrictModel):
    # existing fields...
    motion: Literal["hold", "push_in", "pull_back", "pan", "settle", "reframe", "auto"] = "hold"
    easing: Literal["cosine", "linear", "ease_in", "ease_out", "smoothstep"] = "cosine"
    motion_duration: float = Field(default=1.5, ge=0.1, le=10)
    outcome_framing: Literal["off", "auto"] = "off"
    outcome_budget: int = Field(default=4, ge=0, le=50)
    caption_hold: float | Literal["auto"] = 0.75
    chapter_repeat: Literal["every", "first", "consecutive", "none"] = "every"
    caption_fade: float = Field(default=0.0, ge=0, le=2)


class Action(StrictModel):
    # existing fields...
    pause: float | Literal["auto"] = 3
    motion: Literal["hold", "push_in", "pull_back", "pan", "settle", "reframe"] | None = None
    easing: Literal["cosine", "linear", "ease_in", "ease_out", "smoothstep"] | None = None
    outcome: Outcome | None = None
    observe: list[str] = []
```

Constants, not configuration: `HOLD_AUTO_MAX = 2.0`, `MAX_AUTO_PAUSE = 8.0`,
`STATIC_LIMIT = 2.5`, `HIGHLIGHT_SECONDS`, `RIPPLE_SECONDS` (passed from `effects.py` into the
overlay options).

### 4.3 Compatibility policy

- Existing YAML without new keys loads and behaves identically.
- Existing event logs render identically.
- Default `motion: hold`, `easing: cosine`, `outcome_framing: off`, `caption_hold: 0.75`,
  `chapter_repeat: every`, `caption_fade: 0`, numeric `pause`, `semantics: none` and
  `context_selector: dialog:modal` reproduce the current Relay output.
- New YAML keys are rejected by older DemoForge versions because models are strict. This is
  expected; the README documents the minimum version for DF-06 configuration.
- No field is renamed or removed in schema 2.

### 4.4 Privacy policy for semantic capture

Captured: geometry, visibility, match count, tag name, role, accessible label, truncated visible
text and non-secret form values, only for selectors the workflow author referenced (target,
assertions, `observe`, context).

Never captured: page HTML, full DOM trees, screenshots of assertion targets, cookies, local
storage, network traffic, password values, hidden element text, or elements unrelated to the
workflow. Semantics are off by default; Relay enables `labels` (and `text` only for the documented
baseline run). Text is truncated to `max_text`.

---

## 5. Workstream breakdown

Each workstream follows the same decision template: existing implementation, proposed changes,
affected files, abstractions, backward compatibility, tests, acceptance criteria, risks and
dependencies.

### Workstream A - Visual instrumentation

**Existing implementation.** `diagnose()` in `demoforge/render.py` reports per-scene duration,
camera frame/crop, target and frame visibility, caption fit, card fit, idle gaps and reading-pace
warnings. `FFmpegRenderer.render()` writes `visual-report.json` and adds `caption_hold_seconds`.
`demoforge/cli.py` copies the summary, warnings and notes into `report.json`. The report is
advisory.

**Proposed changes.** Extend `diagnose()` (and its summary) with these metrics. All are estimates
where they depend on the in-page overlay, and the report marks them `"estimated": true`.

```
scene_seconds          = Σ (end_i − start_i)
emphasis_i             = measure of the union of
                           [start_i, start_i + camera_ramp_i]
                           [start_i, start_i + cursor_i]
                           [start_i + cursor_i, start_i + cursor_i + HIGHLIGHT_SECONDS]
                           [action_i, action_i + RIPPLE_SECONDS]
static_inside_i        = max(0, duration_i − emphasis_i)
camera_motion_i        = Σ length of camera segments where |Δzoom| > 1e-3 or focal shift > 0.5 px
camera_coverage        = Σ camera_motion_i / story_seconds
emphasis_coverage      = Σ emphasis_i / story_seconds
reading_need_i         = 1.0 + 0.3 * words_i
unnecessary_i          = max(0, duration_i − measure([0, reading_need_i] ∪ emphasis_i))
caption_blank          = measure(gaps between held caption intervals
                           ∪ [0, first held start] ∪ [last held end, body_end])
outcome_visibility     = per assertion: geometry_available, in_crop_at_start,
                           in_crop_at_outcome, changed, framed_seconds
```

`HIGHLIGHT_SECONDS` and `RIPPLE_SECONDS` move from hardcoded JavaScript literals into
`demoforge/effects.py` Python constants passed through the overlay options, so diagnostics and the
overlay cannot drift.

The report keeps every existing key. It adds `"schema": 2`, a `"metrics"` block per scene and
totals in `"summary"`. Baseline Relay values are recorded to `docs/validation.md` (or an adjacent
JSON artifact) in M1, using the instrumented run.

**Affected files.** `demoforge/render.py` (diagnose and helpers), `demoforge/effects.py` (timing
constants), `tests/test_core.py` or new `tests/test_diagnostics.py`, `docs/architecture.md`.

**Abstractions.** None required. Metric computation is a set of pure helpers over `Scene`,
`CaptionPlan` and `CaptureResult`. If the added code exceeds roughly 150 lines, extract
`demoforge/diagnostics.py` mechanically (AD-011).

**Backward compatibility.** A changes no render input: no scene, caption, camera expression or
FFmpeg argument changes. `visual-report.json` gains keys; `report.json` copies the summary, so it
gains keys too. Consumers that read known keys are unaffected.

**Automated tests.**
- Synthetic `CaptureResult` with known scene times, boxes and captions: assert each metric to
  `1e-3`.
- Empty capture: all metrics are zero, no division by zero.
- Overlapping captions: blank time is never negative.
- Summary keys are a superset of the previous summary.
- A render-planning test asserts `zoom_expressions()` and `captions.ass` content are unchanged for
  a fixed Relay-like scene fixture.

**Acceptance criteria.**
- `visual-report.json` contains static seconds, camera motion coverage, emphasis coverage,
  caption blank intervals, outcome visibility and unnecessary pause seconds for every scene and
  in total.
- Relay baseline is recorded with its capture duration and configuration.
- The generated video for the unchanged Relay workflow has the same duration (±0.05 s), the same
  1920x1080/30 FPS decode result, and identical ASS and camera expression strings.
- All previous tests pass.

**Risks and dependencies.** Emphasis is an estimate because overlay timings are client-side.
Depends on M0. Provides metrics for M4, M5 and M6.

---

### Workstream B - Semantic outcome capture

**Existing implementation.** `perform()` in `demoforge/browser.py` waits for the target, scrolls
it into view, records its pre-action box and dialog-union frame in `story_start`, performs the
action, emits `action_performed`, runs assertions and emits `assertion_passed` with the assertion
model dump, waits for the pause and emits `story_end`. `framing()` unions the target with
`dialog:modal`. Nothing is measured after the action.

**Proposed changes.**
1. Add `describe(page, selector, semantics, max_text) -> dict` in `demoforge/browser.py`.
   Best-effort, bounded (500 ms per selector), never raises into the step.
2. At `story_start`, capture before descriptors for the target, each assertion selector, each
   `observe` selector and the context selector.
3. After assertions, capture after descriptors for the same selectors plus the URL and context
   state. Emit `outcome_captured` (shape in section 4.1).
4. Extend `assertion_passed` with the assertion target descriptor.
5. Emit `capture_meta` after `align()`.
6. Add `CaptureOptions` and `Action.observe` to the configuration.

The descriptor is produced by a single `locator.evaluate` that returns tag, explicit role,
aria-label/label/placeholder, collapsed text, non-secret value and input type. Python truncates
and masks. Geometry comes from `bounding_box()` so it matches the existing coordinate convention.

**Affected files.** `demoforge/browser.py`, `demoforge/config.py`, `tests/test_browser.py`,
`tests/test_core.py`, `docs/architecture.md`.

**Abstractions.** No new class. Descriptors are plain dictionaries matching the JSONL schema. A
class would duplicate the schema and complicate serialization. `CaptureOptions` and `Outcome` are
Pydantic configuration models, consistent with the existing config style.

**Backward compatibility.** All event changes are additive. `scenes_from()` ignores the new
events until M4. `CaptureOptions` defaults to `semantics: none`, so no text is captured by
default. Existing browser behaviour, timeouts and pauses are unchanged except for a few
milliseconds of evaluate time per selector.

**Automated tests.**
- Browser test on the Relay sample: for a step with a selector, `outcome_captured` exists and the
  target after box is present; each assertion has a descriptor; `assertion_passed` has a target.
- Modal step: the context descriptor reflects the open dialog and the closed state after saving.
- Privacy test using `page.set_content` with a password input and a long text node: password value
  is `null`, text length is at most `max_text`.
- Schema test: a schema-1 event fixture and a schema-2 fixture both produce identical scenes for
  the fields the renderer reads.
- Failure test: descriptor errors do not convert a passing step into a failure.

**Acceptance criteria.**
- The Relay capture contains `capture_meta` with `schema: 2`.
- 10 of 10 assertions have a target descriptor with geometry.
- Every selector-based step (10 of 11; `wait` has no selector) has a post-action target descriptor.
- `#toast` is captured when listed in `observe`.
- No descriptor text exceeds `max_text`; password values are never present.
- The rendered video is unchanged from the M1 baseline.

**Risks and dependencies.** Extra evaluates slightly lengthen the recorded scene; bounded and
small. Elements may detach between action and capture; handled as `present: false`. Depends on
M0. Required by M4 and M6.

---

### Workstream C - Dynamic choreography

**Existing implementation.** `camera_shots()` creates one `Shot` per scene. `camera_keyframes()`
returns three point lists (`zoom`, `x`, `y`) with a hold, a cosine ramp of
`min(transition, duration/2)`, held values between scenes and a final return to 1.
`ease_expression()` turns each point list into nested FFmpeg `if(between(on,...))` expressions
with a fixed cosine ease. `zoom_expressions()` wraps x/y with viewport clamping.

Current limitations: one ramp per scene, one easing, no intra-scene movement, and
`ease_expression()` silently drops segments shorter than half a frame, which can leave a gap
evaluating to the wrong value.

**Proposed changes.** Introduce a segment model as the single source of truth:

```python
@dataclass(frozen=True)
class CameraState:
    zoom: float
    x: float
    y: float


@dataclass(frozen=True)
class CameraSegment:
    start: float
    end: float
    begin: CameraState
    end_state: CameraState
    easing: str = "cosine"
```

`camera_segments(project, scenes) -> list[CameraSegment]` composes, per scene:

1. **Entrance** - from the previous held state to the scene's primary target (pre-action frame
   centre and effective zoom) over `min(transition, duration/2)`. This reproduces today's ramp.
2. **Emphasis** (optional) - `push_in`, `pull_back` or `settle` over
   `min(motion_duration, remaining - 0.5)`.
3. **Outcome reframe** (optional) - at `action_time + outcome.delay`, move to the selected outcome
   frame over `min(transition, remaining)`. This takes precedence over emphasis.
4. **Hold** - constant until `scene.end`.

After the last scene, a return-to-1 segment preserves today's behaviour. `camera_keyframes()` is
reimplemented as a projection of the segments, and `ease_expression()` consumes segments with
per-segment easing.

Motion semantics:

| Motion | Behaviour |
| --- | --- |
| `hold` | Entrance ramp then constant. Default; byte-compatible target. |
| `push_in` | After entrance, ease toward `min(target_zoom * 1.10, fit_zoom(frame))`; no-op when already at the cap. |
| `pull_back` | After entrance, ease toward `max(1.0, target_zoom * 0.85)` to reveal context. |
| `pan` | Keep zoom; move the focal point toward the outcome frame centre if an outcome exists and the crop can still contain it, otherwise hold with a diagnostic note. |
| `settle` | Entrance overshoots by at most 4% (clamped to `fit_zoom`) and eases back to the target over 0.4 s. |
| `reframe` | Entrance to the pre-action target, then at the outcome time move and re-zoom to the outcome frame. Equivalent to the outcome reframe with explicit intent. |
| `auto` | Policy choice only: outcome beat with a selected outcome -> `reframe`; summary beat -> `pull_back`; static tail > 0.75 s with zoom headroom -> `push_in`; otherwise `hold`. |

Easing functions over normalized progress `p`:

| Name | Formula |
| --- | --- |
| `cosine` | `0.5 - 0.5*cos(PI*p)` (current) |
| `linear` | `p` |
| `ease_in` | `p*p` |
| `ease_out` | `1 - (1-p)*(1-p)` |
| `smoothstep` | `p*p*(3 - 2*p)` |

Per-step `motion` and `easing` override `visuals.motion` and `visuals.easing`. Explicit motion
always wins over `auto`.

**Affected files.** `demoforge/render.py` (or new `demoforge/camera.py`), `demoforge/config.py`,
new `tests/test_camera.py`, `tests/test_core.py`, `docs/architecture.md`.

**Abstractions.** `CameraState` and `CameraSegment` are justified because three axes and an easing
name travel together and are the unit of numeric testing. A motion-kind class hierarchy is not
justified: each kind is a pure function `(context) -> list[CameraSegment]` in a dictionary
`MOTIONS: dict[str, Callable]`, which is extensible without inheritance. No timeline library is
added.

**Backward compatibility.** `motion: hold` and `easing: cosine` must reproduce the current point
lists exactly for the Relay scene fixture. The M0 golden expression test is the gate. If the
segment projection changes whitespace or drops flat segments, that is a separate reviewed change,
not part of C.

**Automated tests (numeric requirements).**
- A Python mirror `sample_segments(segments, t) -> CameraState` implements exactly the formulas
  used by the expression generator.
- For each easing, 100 samples per segment match hand-computed formulas within `1e-6`.
- Continuity at every segment boundary: `sample(t - eps) ≈ sample(t)` within `1e-3` zoom and
  0.5 px.
- Bounds: `1 <= zoom <= min(1.65, fit_zoom(frame) + eps)` and the target/outcome box is contained
  in the crop at every sample for each motion kind.
- Monotonicity: `push_in` zoom is non-decreasing; `pull_back` is non-increasing and never below 1.
- `settle` ends exactly at the target and never exceeds the fit cap.
- Golden expression strings for a fixed two-scene fixture.
- A segment shorter than one frame is never emitted; the short-segment bug is covered by a test.

**Acceptance criteria.**
- Default `hold` produces the same rendered camera values at all sampled times as the M0 baseline.
- At least five motion kinds are implemented and covered by numeric tests.
- No sample violates crop containment or the configured zoom limits.
- Enabling `push_in` on a static Relay scene increases camera motion coverage in the report.
- Render time increases by less than 10% on the Relay workload.

**Risks and dependencies.** Expression length grows with segments; cap at three motion segments
per scene plus entrance. `zoompan` may jitter at fractional zoom; containment is sampled, not
pixel-verified, so an FFmpeg-guarded test is added in M8. Depends on M0. Required by M4, M5 and M6.

---

### Workstream D - Outcome-aware framing

**Existing implementation.** The camera frames only the pre-action target (union with an open dialog). Assertions are ignored by `scenes_from()`. A step that saves a dialog stays framed on a region that no longer exists for the whole pause (audit, Relay step 5).

**Proposed changes.**
1. `scenes_from()` enriches `Scene` with `step`, `action_time`, `post_box`, `assertions` and
   `observations` from `outcome_captured`.
2. `select_outcome(project, scene) -> dict | None` applies a deterministic strategy:

   ```
   1. If step.outcome exists and enabled and has a selector: return that selector.
   2. If step.outcome exists and enabled is false: return None.
   3. If visuals.outcome_framing == "off": return None.
   4. Build candidates from assertion targets only (not every observed element):
      - present, visible, non-zero box, box area <= 50% of the viewport, box intersects viewport.
      - changed = visibility, text, value or box changed between before and after.
      - score = 3 if the target is a live region/status/alert or newly visible,
                2 if text or value changed,
                1 if only geometry changed.
      - discard score 0 (unchanged).
   5. Sort by (-score, step order, assertion order) and take the first candidate,
      subject to the global outcome budget.
   ```

   The budget counts accepted candidates across the run in chronological order; the default is
   four. Explicit selectors always apply and are excluded from the budget.
3. The selected outcome becomes a camera reframe segment (workstream C) starting at
   `action_time + outcome.delay` and ending at least 0.2 s before the scene end. Zoom is
   `min(fit_zoom(outcome_frame), outcome.zoom or max(current_zoom, 1.15))`, clipped to
   `[1.0, 1.65]`.
4. If the outcome box is already fully contained in the current crop **and** the zoom would not
   change by more than 2%, no segment is emitted (avoid pointless motion).
5. Diagnostics record outcome candidates, the selected target, reasons for rejection and framed
   seconds.

**Affected files.** `demoforge/config.py` (`Outcome`), `demoforge/render.py` (scene enrichment,
selection, camera integration, diagnostics), `tests/test_core.py`, `docs/architecture.md`.

**Abstractions.** `Outcome` is a Pydantic config model. Selection returns a plain descriptor plus
a reason string; no new class is needed. The score function is a small pure helper.

**Backward compatibility.** `outcome_framing` defaults to `off` and `Outcome` is optional, so
schema-1 captures and existing YAML produce identical camera expressions. Enabling affects only
scenes with a selected outcome.

**Automated tests.**
- Synthetic descriptors: explicit override wins; disabled produces none; unchanged target
  produces none; newly visible live region outranks a text change; huge/body/hidden targets are
  rejected; budget limits the count.
- Camera: at the reframe end the outcome is inside the crop; before the reframe the pre-action
  target is inside the crop.
- Relay fixture with DF-06 settings: at most one outcome per step; at least three framed outcomes.
- Disabled configuration: golden camera expressions unchanged.

**Acceptance criteria.**
- At most one outcome is framed per step.
- At most `outcome_budget` automatic outcomes per run, plus explicit overrides.
- Every framed outcome is contained in the crop at the end of its reframe.
- In the Relay run, the updated metric, the filtered result count and the saved-task total are framed when their assertions change.
- With `outcome_framing: off`, output is identical to the M3 baseline.

**Risks and dependencies.** A toast can disappear during a long pause; the reframe starts within 1 s and the descriptor is captured right after assertions. Boxes can shift; the camera is clamped. Depends on B and C.

---

### Workstream E - Narrative and pacing

**Existing implementation.** One scene per step. Caption timing equals scene timing plus a fixed 0.75 s hold. Reading pace is an advisory warning. Chapters are authored per step and may repeat. Transition is the global camera ramp. There is no beat model and no static-time management.

**Proposed changes.** Split into two slices.

**E1 - Pacing mechanics (M5):**

- `reading_need(scene) = 1.0 + 0.3 * words` (existing constants, now shared).
- `caption_hold`:
  - numeric (default `0.75`): current behaviour.
  - `"auto"`: hold to `min(next.start, max(scene.end + 0.75, scene.start + reading_need))`, capped
    at `scene.end + 2.0`. Never overlaps the next scene.
- Static interval management:
  - Classify each scene tail into entrance, emphasis, reading and excess.
  - Never shorten a scene below its reading need.
  - With `motion: auto`, fill excess up to `motion_duration` with a slow push-in when zoom
    headroom exists; otherwise leave it and report it.
  - Report `unnecessary_seconds` per scene and in total; warn when a scene exceeds `STATIC_LIMIT`
    (2.5 s) of neither-reading-nor-emphasis time.
- `pause: "auto"` at capture time:
  ```
  elapsed      = now - scene_started
  auto_pause   = clamp(reading_need + 0.5 - elapsed, 1.0, MAX_AUTO_PAUSE=8.0)
  ```
  Numeric pauses are unchanged. Auto never shortens a scene below its reading need.
- `caption_fade`: when greater than zero, wrap ASS caption and chapter lines with
  `{\fad(in_ms,out_ms)}` where each fade is `min(caption_fade, duration/3)`. Zero emits the same
  ASS bytes as today.

**E2 - Narrative structure (M6):**

- Beat derivation:
  ```
  outcome   : a scene with a selected outcome, or an assertion target that changed
  action    : a scene with assertions but no changed outcome, or an interaction with no assertion
  establish : the first scene of a chapter, or a scene with no assertions and no selector
  summary   : the final scene, or a scene after the last changed outcome
  ```
  Beat is reported in diagnostics and used only when `motion: auto` or `outcome_framing: auto`.
  It is not a new authoring language.
- Chapter grouping: `chapter_repeat` controls the heading:
  - `every` (default): current.
  - `first`: only the first occurrence of each chapter name.
  - `consecutive`: only when the chapter differs from the previous scene.
  - `none`: never.
  With `first`, the duplicated Relay headings on steps 3/5 and 8/9 disappear from the video.
- Transition selection: per-segment easing via workstream C (`visuals.easing`, per-step `easing`)
  and caption fade via E1. No new FFmpeg transition types are added to the single continuous body.
- Outcome beats get a minimum post-reframe hold of 1.0 s when pacing allows; this is a camera
  constraint, not added video time.

**Affected files.** `demoforge/config.py`, `demoforge/browser.py` (auto pause), `demoforge/render.py`, `tests/test_core.py`, `tests/test_browser.py`, `docs/architecture.md`.

**Abstractions.** A `Beat` dataclass (`kind`, `scene_index`, `chapter`) is justified because the
policy and diagnostics both consume it and it has more than one field. No beat DSL is added.

**Backward compatibility.** Every policy is opt-in or default-identical: numeric pauses, 0.75 s
hold, `chapter_repeat: every`, `caption_fade: 0`, `motion: hold`. `pause: auto` changes capture
time only when authored.

**Automated tests.**
- Hold policy: auto extends to reading need but not past the next scene or the 2 s cap; fixed mode matches the existing tests.
- Pacing: a scene shorter than reading need is extended, never truncated; a long scene is never cut.
- `pause: auto` formula is tested as a pure function with explicit `elapsed`, `reading_need` and clamps.
- Chapter grouping: four modes on a fixture with non-consecutive duplicates.
- Beat derivation: Relay-like fixture yields the expected kinds.
- Caption fade: zero produces byte-identical ASS; positive produces `\fad` with expected milliseconds.
- Reading warnings: zero for the Relay DF-06 configuration.
- Default configuration: golden expressions and ASS unchanged.

**Acceptance criteria.**
- Relay with DF-06 settings: zero reading-pace warnings, total caption blank time at most 0.5 s, and no scene shorter than its reading need.
- `unnecessary_seconds` drops by at least 30% versus the M1 baseline when `motion: auto` and `caption_hold: auto` are enabled, without reducing any scene below reading need.
- `chapter_repeat: first` removes the duplicate Relay headings.
- `pause: auto` produces step durations between reading need and reading need + 2 s (excluding action time) and does not increase total capture time versus numeric pauses.
- Default configuration output is unchanged.

**Risks and dependencies.** Caption holds can collide with chapter headings; capped at the next scene. Auto pause changes recorded timing; opt-in and clamped. Beats are heuristics; explicit `motion`/`outcome` always override. Depends on A, B and C for outcome beats; E1 depends only on A.

---

### Workstream F - Application independence

**Existing implementation.** The engine contains no sample-app imports. Everything app-specific lives in `examples/workflow.yaml`, `examples/branding.yaml` and `examples/sample/index.html`. Remaining hardcoded assumptions (audit section 8): native `<dialog>` for modal context in `framing()` and `effects.syncLayer`, single top-level page, Chromium, fixed desktop viewport, heuristic explore selector list.

**Proposed changes.**
1. Add `Project.context_selector: str = "dialog:modal"`. Pass it to:
   - `framing(page, box, context_selector)`;
   - the overlay options, where `syncLayer` uses `document.querySelector(o.context)`.
2. In the overlay, only follow the context element for top-layer stacking when it is a native
   `<dialog>`; otherwise keep the overlay on `document.documentElement` with its maximum z-index.
   This avoids clipping by transformed custom modals.
3. Add a second local sample application, `examples/sample-workspace/index.html`, with:
   - a different layout and viewport (for example 1280x720 with a top bar instead of a sidebar);
   - a non-`<dialog>` modal (`div[role="dialog"]` with a hidden toggle);
   - a custom widget using `role="tab"` (discoverable by the existing explore heuristic);
   - distinct metrics and a status region.
4. Add `examples/workflow-workspace.yaml`: a short 5-step workflow using the second app,
   `context_selector: 'div[role="dialog"]:not([hidden])'`, `capture.semantics: labels`, outcome
   framing on an asserted metric and a chapter grouping example.
5. Document the remaining assumptions and what the second app proves or does not prove.

**Affected files.** `demoforge/config.py`, `demoforge/browser.py`, `demoforge/effects.py`, new `examples/sample-workspace/index.html`, new `examples/workflow-workspace.yaml`, `tests/test_browser.py`, `docs/architecture.md`, `README.md`.

**Abstractions.** Only `context_selector`. The minimum for a second app is a way to describe the app's modal/context element; the rest is already configuration (URL, viewport, selectors, captions, branding, assertions, motion). Plugin discovery, entry points and MCP are explicitly out of scope.

**Backward compatibility.** The default selector is the current literal, so Relay and all existing workflows behave identically.

**Automated tests.**
- Config default is `dialog:modal`; custom values load.
- Browser test on the second sample: `framing()` with the custom selector unions the target with the custom modal.
- Explore discovers the `role="tab"` widget.
- A short capture of the second workflow passes its assertions and produces outcome descriptors.
- A source test scans `demoforge/*.py` for "Relay" and "sample" and asserts none are imported or referenced.

**Acceptance criteria.**
- The second application completes capture and render with its assertions passing.
- No engine change is needed to run it beyond its YAML and the context selector.
- Remaining limitations are documented: top-level document only, Chromium only, desktop viewport, single page, no iframes, native or custom modal handled by selector.
- No plugin discovery, MCP or general-purpose agent is implemented.

**Risks and dependencies.** A custom modal may be clipped or transformed; the overlay fallback handles it. Shadow-DOM widgets may not be discoverable; the workflow uses explicit selectors. Depends on the engine being stable (M6), though the context selector can land earlier with B.

---

## 6. Implementation sequence

Dependency-aware order. The audit's recommended sequence is retained with three adjustments:
a new M0 regression harness; E split into pacing (M5) and narrative (M6); F kept last but with its
context-selector change allowed to land with M2 if the browser files are already open.

### M0 - Regression harness and contracts

- **Scope.** Freeze current behaviour before any production change.
- **Files affected.** `tests/test_contracts.py` (new), maybe `tests/conftest.py`.
- **Implementation approach.** Capture golden outputs from the current code for a fixed Relay-like
  scene fixture: `zoom_expressions()` strings, `captions.ass` bytes, `walkthrough.srt`, the
  `visual-report.json` key set, and a schema-1 event fixture. Add a synthetic `CaptureResult`
  factory. No production code changes.
- **Test plan.** The goldens are the tests. They must pass on the baseline commit.
- **Acceptance criteria.** Golden files/strings recorded; 33 existing tests plus the new contract
  tests pass; no production file touched.
- **Out of scope.** Any refactor or behaviour change.

### M1 - Workstream A: instrumentation and baseline

- **Scope.** Add the metric suite and record the Relay baseline.
- **Files affected.** `demoforge/render.py`, `demoforge/effects.py`, `tests/test_diagnostics.py`
  (new) or `tests/test_core.py`, `docs/architecture.md`, `docs/validation.md` (baseline section).
- **Implementation approach.** Add pure metric helpers and extend `diagnose()` and its summary.
  Move overlay timing constants into options. Run the Relay workflow once and record values.
- **Test plan.** Synthetic metric tests; golden contract; assert no render input changed.
- **Acceptance criteria.** Section 5A. Baseline documented.
- **Out of scope.** Motion, outcome framing, pacing changes, gating.

### M2 - Workstream B: outcome and assertion geometry

- **Scope.** Capture post-action, assertion and observed descriptors with schema 2.
- **Files affected.** `demoforge/browser.py`, `demoforge/config.py`, `demoforge/events.py`
  (docs/constant only), `tests/test_browser.py`, `tests/test_core.py`, `docs/architecture.md`.
- **Implementation approach.** Add `describe()`, before/after capture, `outcome_captured`,
  `capture_meta`, `CaptureOptions`, `Action.observe`.
- **Test plan.** Browser descriptor tests, privacy tests, schema compatibility, failure safety.
- **Acceptance criteria.** Section 5B. Renderer output unchanged.
- **Out of scope.** Using the data for framing (M4), beats (M6).

### M3 - Workstream C: intra-scene camera motion

- **Scope.** Segment model, five-plus motion kinds, per-segment easing, numeric tests.
- **Files affected.** `demoforge/render.py` or new `demoforge/camera.py`,
  `demoforge/config.py`, `tests/test_camera.py` (new), `tests/test_core.py`,
  `docs/architecture.md`.
- **Implementation approach.** Build segments as the source of truth; project to existing point
  lists; keep `hold` as default; add the Python mirror. Extract camera math to `camera.py` with
  re-exports if the file grows past the agreed threshold.
- **Test plan.** Section 5C numeric requirements, golden expressions, crop containment.
- **Acceptance criteria.** Section 5C. Default output identical.
- **Out of scope.** Outcome selection (M4), beat policy (M6).

### M4 - Workstream D: outcome-aware framing

- **Scope.** Scene enrichment, outcome selection, reframe integration, outcome diagnostics.
- **Files affected.** `demoforge/config.py`, `demoforge/render.py`, `tests/test_core.py`,
  `docs/architecture.md`.
- **Implementation approach.** Add `Outcome`; enrich scenes; implement the documented score and
  budget; emit reframe segments; record decisions.
- **Test plan.** Selection fixture, budget, override, camera containment, disabled golden.
- **Acceptance criteria.** Section 5D.
- **Out of scope.** Drawing callouts, dimming or badges.

### M5 - Workstream E1: pacing mechanics

- **Scope.** Caption hold policy, static management, auto pause, caption fade, metrics-driven
  warnings.
- **Files affected.** `demoforge/config.py`, `demoforge/browser.py`, `demoforge/render.py`,
  `tests/test_core.py`, `tests/test_browser.py`.
- **Implementation approach.** Share `reading_need`; extend `hold_scenes`; add the pause policy;
  add ASS fade. Defaults reproduce current behaviour.
- **Test plan.** Hold, pacing, auto pause, ASS fade, Relay reading warnings.
- **Acceptance criteria.** Section 5E1.
- **Out of scope.** Chapter grouping, beats.

### M6 - Workstream E2: beats, chapters and transitions

- **Scope.** Beat derivation, chapter grouping modes, easing/transition selection, outcome beat
  hold, `motion: auto` policy.
- **Files affected.** `demoforge/config.py`, `demoforge/render.py`, `tests/test_core.py`.
- **Implementation approach.** Derive beats from enriched scenes; apply policy only when enabled;
  report applied decisions.
- **Test plan.** Beat fixture, chapter modes, auto policy precedence, golden defaults.
- **Acceptance criteria.** Section 5E2 and the combined E criteria.
- **Out of scope.** New FFmpeg transitions, post-production drawing.

### M7 - Workstream F: second-application validation

- **Scope.** `context_selector`, second sample app and workflow, documented assumptions.
- **Files affected.** `demoforge/config.py`, `demoforge/browser.py`, `demoforge/effects.py`,
  `examples/sample-workspace/index.html` (new), `examples/workflow-workspace.yaml` (new),
  `tests/test_browser.py`, `docs/architecture.md`, `README.md`.
- **Implementation approach.** Implement the selector, build the sample, run explore, capture,
  render and review.
- **Test plan.** Section 5F plus a full render of the second app.
- **Acceptance criteria.** Section 5F.
- **Out of scope.** Plugin discovery, MCP, multi-page, iframes, non-Chromium.

### M8 - Quality gates and final validation

- **Scope.** End-to-end FFmpeg-guarded test, final golden refresh, Relay before/after render,
  documentation and validation report.
- **Files affected.** `tests/test_e2e.py` (new), `tests/test_contracts.py`, `docs/validation.md`,
  `PLAN.md`, `README.md`.
- **Implementation approach.** Generate a tiny synthetic capture (two scenes, 3 s) and render
  through FFmpeg; validate output. Run the Relay workflow with DF-06 settings and compare against
  the M1 baseline and the recorded 77.20 s video. Extract frames and review.
- **Test plan.** E2E guarded by FFmpeg availability (`skipif`), full suite, manual contact sheet.
- **Acceptance criteria.** Global criteria in section 9; final report updated.
- **Out of scope.** CI configuration (no `.github/` exists and it is not required by DF-06),
  strict-fail diagnostics.

**Why this order.** M0 protects every later change. A precedes output-changing work because its
numbers define success. B precedes D because D cannot select what is not captured. C precedes D
because a reframe is a camera segment. E1 can run in parallel with C/D (it only needs A); E2 needs
B, C and D. F validates the finished engine and is cheapest to run once. M8 closes with evidence.

---

## 7. Implementation dependency graph

```mermaid
flowchart TD
    M0[M0 Regression harness] --> M1[M1 Instrumentation + baseline]
    M0 --> M2[M2 Outcome capture]
    M0 --> M3[M3 Camera motion]
    M1 --> M5[M5 Pacing mechanics]
    M1 --> M4[M4 Outcome framing]
    M2 --> M4
    M3 --> M4
    M2 --> M6[M6 Beats, chapters, transitions]
    M3 --> M6
    M4 --> M6
    M5 --> M6
    M6 --> M7[M7 Second application]
    M7 --> M8[M8 Quality gates]
    M5 --> M8
```

Parallelisable after M0: M1 and M2 (different primary files), then M3. M4 and M5 can overlap once
M1-M3 land. Merge order should remain M0, M1, M2, M3, M4, M5, M6, M7, M8 to minimise conflicts in
`demoforge/render.py` and `demoforge/config.py`.

---

## 8. Testing strategy

**Test pyramid.**

1. **Pure unit tests (majority).** No browser, no FFmpeg: config defaults and validation, camera
   mirror, easing, segment continuity and containment, metrics on synthetic captures, hold
   policy, chapter grouping, beat derivation, outcome selection, descriptor truncation and
   masking (where pure), schema compatibility.
2. **Golden/snapshot tests.** Zoom/x/y expressions for a fixed scene fixture, `captions.ass`
   bytes for fixed scenes, SRT, summary key superset. Stored as strings in tests, not generated
   files, so failures are readable.
3. **Browser integration (Chrome required, as the current suite already is).** Descriptor capture,
   modal before/after, privacy on a synthetic page, context selector on the second app, explore.
4. **FFmpeg integration (guarded).** A tiny synthetic capture rendered through `FFmpegRenderer`
   and `validate_output`; skip when FFmpeg is unavailable. This closes the audit's "no end-to-end
   render test" gap without adding a dependency.
5. **Manual visual review (documented, not automated).** Render Relay with DF-06 settings, extract
   frames at each scene midpoint, build a contact sheet, compare with the M1 baseline, and record
   the observations in `docs/validation.md`.

**Commands.**

```powershell
python -m pytest -q
python -m pytest -q tests/test_camera.py tests/test_contracts.py
demoforge render examples/workflow.yaml --output output/df06-followup
demoforge render examples/workflow-workspace.yaml --output output/df06-second-app
```

**Test data.** Synthetic `CaptureResult` factories with explicit events; the Relay capture's
`events.jsonl` fixture committed as a small excerpt (not the video); the second sample app is
local HTML.

**Determinism.** Camera and metrics tests use fixed times and boxes. Browser tests depend on the
installed Chrome; they already do today. The FFmpeg test is skipped when FFmpeg is absent.

**No new dependencies.** pytest, Playwright, Pillow and FFmpeg already exist.

---

## 9. Acceptance criteria (global)

| ID | Criterion | Target | Verification |
| --- | --- | --- | --- |
| AC-1 | Default behaviour preserved | Relay fixture: identical ASS text and camera expression values; video duration ±0.05 s; all 33 baseline tests pass | Golden contracts, M0/M8 |
| AC-2 | Instrumentation | Report v2 contains all six metric families and a recorded Relay baseline | M1 report |
| AC-3 | Outcome capture | 10/10 assertion descriptors, post-action target for 10/11 steps, `capture_meta` schema 2 | Relay `events.jsonl` |
| AC-4 | Privacy | No text above `max_text`; no password value; semantics off by default | Unit and browser tests |
| AC-5 | Camera model | Default hold identical; at least 5 motion kinds; numeric mirror and containment tests | `tests/test_camera.py` |
| AC-6 | Outcome framing | At most 1 per step; budget respected; explicit override wins; at least 3 Relay outcomes with DF-06 settings | Fixture + Relay run |
| AC-7 | Pacing | Zero reading warnings; caption blank at most 0.5 s; no scene below reading need; unnecessary seconds down at least 30% | Relay run + report |
| AC-8 | Independence | Second app renders with assertions passing; no app names in `demoforge/` | M7 run |
| AC-9 | Quality gate | FFmpeg-guarded E2E passes where available; full suite green; no new dependency | M8 |
| AC-10 | Documentation | `docs/architecture.md`, `docs/validation.md`, `README.md`, `PLAN.md` updated | Review |

Per-workstream criteria are in section 5.

---

## 10. Risks and mitigations

| Risk | Severity | Likelihood | Mitigation |
| --- | --- | --- | --- |
| FFmpeg expression growth and render slowdown with more camera segments | High | Medium | Cap 3 motion segments per scene plus entrance; skip no-op and sub-frame segments; measure render time; fall back to hold |
| `zoompan` jitter or crop error at fractional zoom | High | Medium | Clamp focal point and zoom; sample containment; FFmpeg-guarded E2E; keep zoom limits conservative |
| Outcome reframe targets a transient toast or a stale element | Medium | High | Capture immediately after assertions; reframe delay at most 1 s; explicit overrides; diagnostics record rejection reasons |
| Event schema drift breaks consumers | Medium | Medium | Additive-only changes; `capture_meta` version; schema fixtures; document in `docs/architecture.md` |
| Sensitive application text ends up in `events.jsonl` | High | Low | Allowlist, truncation, password masking, semantics off by default; dedicated tests |
| Default output regresses while adding features | High | Medium | M0 goldens; opt-in flags; per-milestone before/after diff |
| `render.py` monolith causes merge conflicts or refactor bugs | High | Medium | Sequential milestones; extract camera math at M3 with re-exports; no unrelated refactor |
| Residual 1-3 frame event/footage offset makes reframes feel late | Medium | Medium | Conservative delays; no hard cuts at scene boundaries; manual frame review |
| Browser tests are environment-dependent and flaky | Medium | High | Keep them minimal; all selection and camera logic tested without a browser; document Chrome requirement |
| No generated artifacts in this checkout, so baseline claims cannot be re-verified | Medium | Certain | M1 regenerates the baseline and records it; this plan labels all derived numbers |
| Older DemoForge rejects new YAML keys | Low | Medium | Document the minimum version; strict validation is intentional |
| Caption hold collides with the next chapter heading | Low | Medium | Cap at `next.start`; ASS overlap tests |
| Transition variety harms readability | Medium | Low | Defaults off; reading-pace checks; manual review |
| Second app exposes unsupported capabilities (iframes, shadow DOM, non-Chromium) | Medium | High | Choose a sample inside the supported envelope; document the rest as out of scope |
| `pause: auto` shortens a scene the author expected to be long | Medium | Low | Opt-in, reading-need floor, 8 s cap, report actual pause per step |
| Multiple elements match an outcome selector | Low | Medium | Use first match and record `count`; recommend explicit unique selectors |
| FFmpeg version differences in validation parsing | Low | Medium | No new parsing; E2E guarded; existing `validate_output` unchanged |

**Dependencies:** Chrome for browser tests, FFmpeg with libx264/libass/zoompan for the E2E test,
the Relay sample app, and no new Python packages.

---

## 11. Scope boundaries

**In scope.**

- Workstreams A-F as described, with their tests and documentation.
- Event schema 2 (additive), camera segment model, outcome selection, pacing policy, beat
  derivation, chapter grouping, caption fade, context selector, second sample application.
- `visual-report.json` v2 and the accompanying `docs/validation.md` evidence.
- The FFmpeg-guarded end-to-end test.

**Out of scope.**

- Audio narration or any audio track.
- Plugin discovery, entry-point registries, MCP integration, or a general-purpose application
  agent.
- Multi-tab, multi-page, iframe, cross-origin frame, shadow-DOM-deep automation, non-Chromium
  browsers.
- LLM-based story generation, semantic visual review or any mandatory LLM/API dependency.
- Post-production callout drawing, spotlight/dimming or annotation overlays.
- Strict-fail diagnostics or a new CLI gate.
- Job model, resume, partial-output cleanup, CI configuration.
- New dependencies.
- Changing the default Relay output or rewriting the capture/composition pipeline.

---

## 12. Handoff

Planning is complete. Implementation must not start until the plan and the decisions are
approved. The companion document is `DF06_ARCHITECTURE_DECISIONS.md`.

Open questions for approval:

1. Approve the configuration names in section 4.2 (`motion`, `easing`, `outcome`, `caption_hold`,
   `chapter_repeat`, `caption_fade`, `context_selector`, `capture`).
2. Approve the default outcome budget of four and the "one outcome per step" rule.
3. Approve `pause: "auto"` semantics and the 8 s cap.
4. Approve extracting camera mathematics to `demoforge/camera.py` at M3 if it improves testability.
5. Approve the second sample application's shape (custom modal, tab widget, 1280x720).
6. Confirm that strict diagnostics, callout drawing and CI remain deferred.

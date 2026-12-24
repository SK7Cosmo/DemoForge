# DF-06 Baseline Audit

**Phase:** DF-06 Visual Intelligence & Storytelling Refinement
**Branch:** `feature/df-06-visual-intelligence`
**Baseline:** `main` at `0df562e` (merged presentation refinement on top of `v0.1.0`, tag `4ac2c21`)
**Date:** 2026-12-23
**Scope:** Read-only audit. No production code, walkthrough, configuration or dependency was modified.

## Classification legend

- **[Verified]** Functionality located in source and, where practical, exercised.
- **[Partial]** Implemented for a narrow case only.
- **[Missing]** No supporting implementation exists.
- **[Assumption]** Behaviour depends on an implicit assumption that has not been validated.

## Evidence availability

The repository is clean, but this checkout's `output/` directory is empty: the generated Relay videos, reports and contact sheets referenced by `README.md` and `docs/validation.md` are not present. The Relay walkthrough was therefore audited from its authoring sources (`examples/workflow.yaml`, `examples/sample/index.html`, `examples/branding.yaml`), the recorded measurements in `docs/validation.md`, and the renderer code that produces the output. Where a claim depends on the missing artifacts it is marked as recorded evidence rather than re-verified. `python -m pytest -q` on this branch: **33 passed in 31.93 s**.

---

## 1. Executive summary

Vouchreel is a compact, local-first Python pipeline that records a real Chromium session with Playwright, logs structured events, and composes a branded 1080p/30 FPS MP4 with FFmpeg, ASS captions, Pillow title cards and a `zoompan` camera. It is well-factored for its size, strictly validated, and has meaningful geometric diagnostics.

The strongest parts of the system are deterministic: configuration validation (`vouchreel/config.py`), camera framing and clamping math (`vouchreel/render.py`), caption fitting (`vouchreel/render.py`), and the event clock (`vouchreel/events.py`). The weakest part is the intelligence layer. Storytelling is entirely hand-authored in YAML, and the capture has no semantic model of the application beyond the geometry of a single target element at the start of each step.

The Relay walkthrough exposes this clearly:

- **Excessive static intervals.** The workflow's explicit pauses total 54 s of the roughly 63.5 s browser capture (about 85%). Each scene is a single static camera shot; motion happens only in the ~0.65 s ramp at a scene's start, and only when zoom or focal point changes.
- **Insufficient visual emphasis.** Only step 4 requests a zoom (`1.4`, clamped to `1.31`). The other 10 of 11 scenes render at full frame with no camera movement and no post-production focus.
- **Interaction-to-outcome representation.** The renderer uses only `story_start`/`story_end`. `action_performed`, `assertion_passed` and post-action geometry are logged but never influence framing or timing, so changed metrics, toasts and filtered result lists are not visually called out.
- **Narrative pacing.** Chapters and captions are authored per step with no beat structure, no outcome dwell and no transition variety; repeated chapter labels appear on steps 3/5 and 8/9.

The core is genuinely application-independent (no sample-app imports in `vouchreel/`), but that independence rests on assumptions: a single top-level page, Chromium, a native `<dialog>` for modal context, and an event clock that can only be approximated against the recorder timeline.

DF-06's highest-leverage direction is not a new architecture. It is to enrich the existing scene/event/camera model with intra-scene motion, outcome-aware framing, pacing policy and a small amount of captured semantics, while keeping the current renderer as the default path.

---

## 2. Current architecture

### Stack [Verified]

| Concern | Choice | Location |
| --- | --- | --- |
| Language/runtime | Python >= 3.10 | `pyproject.toml` |
| Packaging | setuptools, console script `vouchreel` | `pyproject.toml` |
| Config/schema | Pydantic v2 strict models + PyYAML | `vouchreel/config.py` |
| Browser automation | Playwright sync API (Chromium) | `vouchreel/browser.py` |
| Image/text | Pillow (cards, caption metrics) | `vouchreel/render.py` |
| Video | FFmpeg CLI via `subprocess` | `vouchreel/render.py` |
| CLI | Typer | `vouchreel/cli.py` |
| Tests | pytest | `tests/` |

No server, database, queue, frontend or network service is involved. Everything runs locally.

### Modules and responsibilities

| Module | Responsibility | Status |
| --- | --- | --- |
| `vouchreel/config.py` | Strict YAML schema: branding, cards, actions, assertions, visuals, project; relative URL and branding resolution | [Verified] |
| `vouchreel/events.py` | `Event` dataclass and append-only JSONL `EventLog` with monotonic clock and `align()` | [Verified] |
| `vouchreel/interfaces.py` | `CaptureResult`, `CaptureProvider`, `Renderer`, `BrowserEffects` protocols | [Verified] (protocols only) |
| `vouchreel/browser.py` | Browser launch, exploration, action execution, assertions, framing union, capture orchestration | [Verified] |
| `vouchreel/effects.py` | Inject shadow-DOM cursor/highlight/ripple overlay into the real page | [Verified] |
| `vouchreel/render.py` | Scene extraction, layout, caption planning/ASS/SRT, camera expressions, cards, diagnostics, FFmpeg composition, decode validation | [Verified] |
| `vouchreel/cli.py` | `init`, `validate`, `explore`, `render`, `doctor` commands | [Verified] |

### Layers and data flow

The four-layer description in `docs/architecture.md` matches the code: configuration (`config.py`), browser execution (`browser.py` + `effects.py` + `events.py`), visual effects (DOM overlay plus renderer-side camera/captions in `render.py`), and composition (`render.py`). Dependency injection exists in name through `interfaces.py`, but the CLI wires concrete `PlaywrightCapture` and `FFmpegRenderer` directly (`vouchreel/cli.py`), and no plugin discovery exists.

### Architectural notes

- `vouchreel/render.py` is a 585-line module mixing layout constants, caption typography, camera math, FFmpeg expression generation, card rendering, diagnostics and process orchestration. [Verified] This is the main structural debt.
- The pipeline is synchronous and single-pass; there is no job model, resume, or partial-output cleanup. `render` requires an empty output directory (`vouchreel/cli.py`).
- The event stream is untyped (`data: dict`) with no schema version (`vouchreel/events.py`). [Verified]

---

## 3. Existing DF-01–05 capabilities

| Phase | Capability | Status | Evidence |
| --- | --- | --- | --- |
| DF-01 | Installable package, five Typer commands, strict YAML validation, structured events, provider protocols | [Verified] | `pyproject.toml`, `vouchreel/cli.py`, `vouchreel/config.py`, `vouchreel/events.py`, `vouchreel/interfaces.py` |
| DF-02 | Chromium session, DOM/accessibility exploration, target bounds, navigate/click/type/scroll/hover/wait/select, assertions | [Verified] | `vouchreel/browser.py` (`perform`, `explore`, `check_assertion`) |
| DF-03 | Animated cursor and ripple, target highlight, eased zoom/pan, benefit captions, chapters, reading pauses, branded bookends | [Verified] with limits | `vouchreel/effects.py`; `vouchreel/render.py` (`camera_keyframes`, `plan_captions`, `make_card`) |
| DF-04 | Continuous Playwright WebM recording, FFmpeg H.264 composition, 1080p/30 FPS, SRT, keyframes, decode validation | [Verified] | `vouchreel/browser.py` (`PlaywrightCapture`), `vouchreel/render.py` (`FFmpegRenderer`, `validate_output`) |
| DF-05 | Relay sample workspace and reusable YAML workflow; first full render | [Verified] for source; generated artifact [Missing] from checkout | `examples/sample/index.html`, `examples/workflow.yaml`; `docs/validation.md` |
| DF-06 (prior slice) | Presentation refinement: clock alignment, camera clamping, caption stacking, caption hold, visual diagnostics | [Verified] merged into `main` | `vouchreel/render.py`, `vouchreel/events.py`, `docs/validation.md`; branch `feat/df-06-presentation-refinement` |

The baseline branch already contains a merged DF-06 presentation-refinement slice. The new `feature/df-06-visual-intelligence` branch was created from `main` so that all existing work is preserved. `v0.1.0` remains at `4ac2c21` for comparison.

---

## 4. Recording-to-rendering data flow

### Capture path [Verified]

1. `load_project()` reads YAML, resolves a relative `url` to a `file://` URI and a branding filename relative to the workflow (`vouchreel/config.py`).
2. `PlaywrightCapture.capture()` creates the output directory, launches Chromium, constructs an `EventLog`, then a browser context with `record_video_dir` and `record_video_size` equal to the viewport (`vouchreel/browser.py`).
3. `DOMEffects.install()` injects the overlay init script (`vouchreel/effects.py`).
4. The first page loads; `log.align()` re-bases the event clock at that moment because the recorder timeline starts near first paint (`vouchreel/browser.py`, `vouchreel/events.py`).
5. For each step: `step_started`; target wait/scroll/bounding box; `story_start` with caption, chapter, box, dialog-union frame and requested zoom; cursor move and highlight; the action; `action_performed`; each assertion; the authored pause; `story_end`; optional keyframe screenshot; `step_passed`.
6. On success `capture_complete` yields the capture duration. On failure `step_failed` is emitted with an error and a `failure.png` screenshot is attempted, then the exception propagates.
7. The context closes in `finally`, finalising the WebM; `CaptureResult(footage, events, duration)` is returned.

### Event vocabulary [Verified]

`navigation`, `step_started`, `story_start`, `action_performed`, `assertion_passed`, `story_end`, `step_passed`, `step_failed`, `capture_complete` (`vouchreel/browser.py`). Each event carries `kind`, `time`, `step`, `data`.

### What the event stream carries and does not carry

- Carries: action name, selector, caption, chapter, requested zoom, pre-action target box, pre-action dialog-union frame, assertion model dumps, URL, error text. [Verified]
- Does not carry: post-action geometry, assertion target boxes, DOM text/role/label, accessibility snapshot during capture, before/after state diff, changed-region information, per-frame timestamps from the recorder. [Missing] The accessibility snapshot exists only in the standalone `explore` command (`vouchreel/browser.py`).
- Semantic information is therefore limited to what the author wrote in YAML plus the geometry of one element at step start. [Verified]

### Render path [Verified]

1. `scenes_from()` pairs `story_start` with `story_end` per step and copies only known `Scene` fields (`vouchreel/render.py`).
2. `hold_scenes()` extends each caption into the next scene's gap by at most `HOLD_LIMIT = 0.75 s`, capped by capture duration.
3. `export_subtitles()` plans captions, writes `captions.ass` in body time and `walkthrough.srt` offset by the opening card duration.
4. `make_card()` renders opening/closing PNGs and short MP4s with fades.
5. `zoom_expressions()` builds FFmpeg `z`/`x`/`y` expressions from per-scene shots.
6. The body is filtered with `fps`, `zoompan`, `pad`, `ass`, and in/out fades, then encoded with libx264 (`-an`, silent).
7. Opening, body and closing are concatenated with the concat demuxer and stream copy into `walkthrough.mp4`.
8. `validate_output()` runs a full FFmpeg decode and checks duration, `1920x1080` and `30 fps`; `cli.render()` adds step/assertion counts and the visual summary into `report.json`.

### Timing model [Partial]

Scene times come from `time.monotonic()` re-based after navigation. The recorder's first-frame timestamp is not exposed by Playwright, so a one-to-three-frame residual offset remains (documented in `PLAN.md` and `docs/validation.md`). No per-frame or per-action video timestamp is available to the renderer. [Assumption] Linear mapping between event time and video time.

---

## 5. Storytelling pipeline

### Scene generation [Verified, authored only]

One `Scene` is produced per successful workflow step, from `story_start` to `story_end` (`vouchreel/render.py`, `scenes_from`). There is no scene segmentation inside a step, no merging of related steps, and no generated scenes.

### Narrative structure [Missing as automation; Verified as authoring]

Structure is whatever the YAML author writes: step order, `chapter`, `caption`, `pause`, `zoom`, `highlight`. The Relay workflow has 11 steps with chapters such as `THE CHALLENGE`, `A SHARED VIEW`, `CREATE A DELIVERABLE`, `KEEP WORK CURRENT`, `FOCUS THE TEAM`, `FIND THE RIGHT TASK`, `THE WHOLE PICTURE`, `MAKE PROGRESS VISIBLE` (`examples/workflow.yaml`). There is no beat model, no problem/solution arc, no chapter grouping with own durations, and no automatic story drafting. `PLAN.md` lists automatic story generation as pending.

### Captions and narration [Partial]

- Captions are text only. Narration as audio does not exist: the encoder always uses `-an` (`vouchreel/render.py`, `ENCODE`). "Narration" in the current product is caption copy.
- Caption timing equals scene timing, extended into short gaps (`hold_scenes`). SRT adds the opening-card duration; ASS is in body time (`vouchreel/render.py`, `export_subtitles`).
- Caption typography is fitted per scene with explicit wrapping, adaptive size and overflow diagnostics (`plan_captions`, `fit_text`).

### Durations and transitions [Partial]

- Duration is emergent: cursor move + action + assertions + authored `pause` (`vouchreel/browser.py`, `perform`).
- Camera ramp is `min(transition, duration/2)` at each scene start with cosine easing; the global `transition` (0.65 s in the example) is the only easing control (`vouchreel/render.py`, `camera_keyframes`, `ease_expression`).
- Captions hold at most 0.75 s into gaps; longer gaps are uncovered.
- There is no per-scene transition selection, no cross-fade between captions, and no dwell policy based on reading time beyond an advisory warning.

---

## 6. Visual choreography capabilities

### Camera model [Verified]

`camera_shots()` creates exactly one `Shot` per scene: effective zoom and focal point (viewport centre when zoom is 1 or no box). `camera_keyframes()` emits a hold at the scene start followed by a cosine ramp to the shot's zoom/focal point; adjacent shots hold the previous zoom rather than dipping to 1; after the last scene the zoom eases back to 1 (`vouchreel/render.py`). `framing_box()` unions the target with a minimum context size, pads by `camera_margin`, and shifts inside the viewport. `fit_zoom()` and `effective_zoom()` clamp the authored zoom so the frame stays visible. `crop_rect()` and `contains()` feed diagnostics.

### Zoom and pan

- **Zoom [Verified]:** implemented through FFmpeg `zoompan` with the authored limit (1.0–1.65), camera clamp, and minimum framed area.
- **Pan [Verified, implicit]:** only as the consequence of a focal-point change during a ramp. There is no explicit pan-only shot, no pan across a large page, and no camera move that starts and ends inside one scene.
- **Intra-scene motion [Missing]:** after the initial ramp, a shot is constant until its end. Long pauses are perfectly static.

### Focus and highlighting

- **In-page [Verified]:** the shadow-DOM overlay draws a cursor, a highlight box, and a click ripple (`vouchreel/effects.py`). The highlight fades after 1400 ms regardless of the scene's pause; the ripple lasts 760 ms; the cursor starts at an arbitrary 82%/84% position.
- **Post-production [Missing]:** no renderer-side focus, spotlight, dimming, blur, arrow, callout or annotation exists. Emphasis is limited to the camera crop and the baked-in overlay.

### Timeline and animation controls [Partial]

Controls are the global `visuals` block (`cursor_duration`, `transition`, `camera_margin`, `camera_min_ratio`, `caption_max_lines`) plus per-step `zoom`, `highlight`, `pause`, `keyframe` (`vouchreel/config.py`). There is no per-step easing, delay, motion path, keyframe editor, or timeline abstraction beyond the scene list.

### Static intervals [Partial]

- Camera holds between scenes; captions hold up to 0.75 s.
- Gaps over 1 s are recorded as notes in `visual-report.json`; they do not change the render (`diagnose`).
- There is no automatic pause shortening, no motion fill, no idle trimming inside a scene, and no "dead air" metric in the summary beyond `idle_seconds` (gaps only, not static time inside scenes).

---

## 7. Relay walkthrough gap analysis

The Relay walkthrough is `examples/workflow.yaml` against `examples/sample/index.html`. Generated artifacts are absent from this checkout; figures below come from the workflow source and the recorded results in `docs/validation.md` (77.20 s final video, 63.531 s capture at v0.1.0).

### Excessive static intervals [Verified by construction]

- Sum of authored `pause` values: 6+5+4+5+5+5+6+4+5+4+5 = **54 s** of a ~63.5 s capture (~85%).
- Each scene has one shot; after the ramp the frame is fixed. With `pause` 4–6 s, most of the video is a static frame with a fading highlight.
- Caption gaps beyond 0.75 s are blank of held caption, though the camera remains.
- The highlight disappears after 1.4 s, leaving 2.6–4.6 s with no on-screen emphasis in typical scenes.

### Insufficient visual emphasis [Verified]

- Only step 4 sets `zoom: 1.4` (effective 1.31); every other step is 1.0, so there is no camera movement at all in 10 of 11 scenes.
- Step 2 explicitly disables highlighting (`highlight: false`) while hovering `.summary`.
- Emphasis is never applied to outcomes such as `#total`, `#progress`, `#result-count` or the toast, even though assertions check them.
- At full frame the entire 1600×900 dashboard (including a 275 px sidebar) is shown; 17 px app text stays 17 px in a 1080p frame.

### Application framing [Partial]

- The body is 1600×900 at 1:1, positioned at y=12, with a 168 px caption band (`layout`, `vouchreel/render.py`). This is a clean composition for the default viewport.
- No adaptation exists for a smaller viewport beyond downscaling; there is no app-chrome awareness (sidebar/header/panel), no per-step "context vs detail" framing policy, and no safe-area concept for toasts or dialogs other than the native-modal union.
- The `camera_min_ratio` default (0.32) can force a fairly wide frame for small targets, weakening emphasis.

### Camera choreography [Partial]

- Strength: clamped zoom, modal-aware frame, held zoom between shots, cosine easing, return to full frame at the end.
- Gaps: no intra-scene push-in/settle, no pan path, no target re-acquisition after an action, no shot variety (establishing/medium/close), no motion during reading pauses, and no easing variants. `camera_keyframes` is a single ramp per scene.

### Interaction-to-outcome representation [Missing]

- `perform()` computes the target box **before** the action (`vouchreel/browser.py`). For step 5 (`#save-task`) the dialog is open at framing time and closes on click, so the camera stays framed on a dialog region that no longer exists for the 5 s pause.
- Assertions log only their model dump, not the asserted element's box, and the renderer ignores assertion events entirely (`scenes_from` reads only `story_start`/`story_end`).
- State changes are identified only by explicit assertions in YAML; there is no automatic before/after comparison, no changed-region detection, and no outcome caption unless the author writes one on the next step.
- The success toast (`#toast`) is never targeted or framed.

### Narrative pacing [Partial]

- Chapters repeat (`CREATE A DELIVERABLE` on steps 3 and 5; `FIND THE RIGHT TASK` on 8 and 9), which flattens the arc.
- Every step has nearly equal weight; there is no short beat, no outcome beat, no summary beat.
- Captions are 8–12 words with 4–6 s of dwell; reading pace is now checked, but only as an advisory warning.
- Step 8 clears the search with `type` and an empty string, then step 9 filters Completed; the sequence reads as tool operation rather than a story of a deliverable's lifecycle.

---

## 8. Application-specific dependencies

### Hardcoded assumptions

| Assumption | Location | Classification |
| --- | --- | --- |
| Modal context is a native `<dialog>` matching `dialog:modal` | `vouchreel/browser.py` (`framing`), `vouchreel/effects.py` (`syncLayer`) | [Verified] limitation; app-specific |
| Single top-level page; overlay refuses to run in iframes (`window !== window.top`) | `vouchreel/effects.py` | [Verified] |
| Effects only attach to the top document or an open native modal | `vouchreel/effects.py` | [Verified] |
| Interactive elements match a fixed heuristic selector list | `vouchreel/browser.py` (`explore`) | [Verified]; incomplete for custom widgets |
| Chromium only (`playwright.chromium`), optional channel | `vouchreel/browser.py` (`launch`) | [Verified] |
| Desktop viewport, device scale 1, fixed recording size | `vouchreel/browser.py` (`capture`) | [Verified] |
| Arial/Windows font path first, DejaVu fallback; ASS uses `brand.font` by name | `vouchreel/render.py` (`font`) | [Assumption]: installed font may differ from measured font |
| Event time maps linearly to video time | `vouchreel/events.py`, `vouchreel/render.py` | [Assumption] with measured 1–3 frame residual |
| First navigation is the recording origin | `vouchreel/browser.py` (`log.align()`) | [Assumption] |
| Workflow is a linear sequence of single-target actions | `vouchreel/config.py` | [Verified] design |
| SPA readiness equals target visibility / assertion completion | `vouchreel/browser.py` | [Assumption]: no network-idle or app-ready signal |
| Caption font metrics from Pillow match libass | `vouchreel/render.py` | [Assumption] documented |
| 1920×1080 and "30 fps" strings appear in FFmpeg output | `vouchreel/render.py` (`validate_output`) | [Assumption]: brittle to FFmpeg wording |

### Adapters and extension points [Partial]

- `CaptureProvider`, `Renderer`, `BrowserEffects` (`vouchreel/interfaces.py`) are real Python protocols, and `PlaywrightCapture`/`FFmpegRenderer`/`DOMEffects` implement them.
- There is no registry, entry point, or CLI flag to select an alternative implementation. `cli.py` hardcodes the concrete classes.

### Could a second application use the pipeline? [Verified with caveats]

Yes for another single-page desktop Chromium app: the core has no sample-app imports (grep for Relay/sample in `vouchreel/` returns nothing), the URL and every selector come from YAML, `explore` helps discover elements, and branding is file-driven. It would require hand-authored captions, chapters and zoom, would inherit the native-dialog and single-page limits, and would have no semantic understanding beyond selectors. Non-dialog modals, shadow-DOM widgets, iframes, multi-tab flows and non-Chromium browsers would not be framed or overlaid correctly.

---

## 9. Reusable components

| Component | Path | Reuse |
| --- | --- | --- |
| Strict config schema and YAML loading | `vouchreel/config.py` | Direct |
| Event model and JSONL log with clock alignment | `vouchreel/events.py` | Direct |
| Capture/renderer/effects protocols | `vouchreel/interfaces.py` | Direct |
| Playwright action executor and assertion helper | `vouchreel/browser.py` (`perform`, `check_assertion`) | Direct |
| DOM/accessibility exploration | `vouchreel/browser.py` (`explore`) | Direct |
| Pointer/highlight/ripple overlay | `vouchreel/effects.py` | Direct, single-page/native-dialog only |
| Scene extraction and caption hold | `vouchreel/render.py` (`scenes_from`, `hold_scenes`) | Direct |
| Composition layout | `vouchreel/render.py` (`layout`) | Direct |
| Caption fitting, ASS/SRT export | `vouchreel/render.py` (`fit_text`, `plan_captions`, `export_subtitles`) | Direct |
| Camera framing, clamping, keyframes, easing | `vouchreel/render.py` (`framing_box`, `fit_zoom`, `effective_zoom`, `crop_rect`, `camera_keyframes`, `ease_expression`) | Direct; the natural extension point for DF-06 |
| Card rendering | `vouchreel/render.py` (`make_card`, `card_layout`) | Direct |
| Visual diagnostics | `vouchreel/render.py` (`diagnose`) | Direct; extend, do not replace |
| FFmpeg orchestration and decode validation | `vouchreel/render.py` (`run_ffmpeg`, `FFmpegRenderer`, `validate_output`) | Direct |

---

## 10. Technical debt and risks

| Risk | Location | Impact | Severity |
| --- | --- | --- | --- |
| Monolithic renderer mixing layout, typography, camera math, diagnostics and process control | `vouchreel/render.py` | Hard to extend safely | High |
| Camera expressed as nested FFmpeg `if()` strings | `vouchreel/render.py` (`ease_expression`) | Difficult to test/debug; expression grows with scene count | High |
| Untyped event payloads, no schema version | `vouchreel/events.py`, consumers in `render.py` | Silent breakage for external consumers | Medium |
| Pre-action geometry only; stale frame after actions that remove the target | `vouchreel/browser.py` (`perform`) | Mis-framed outcome scenes | High |
| No post-action state capture or semantic metadata | `vouchreel/browser.py` | Blocks outcome-aware storytelling | High |
| Recorder/event clock residual offset | `vouchreel/events.py`, `vouchreel/browser.py` | 1–3 frames of drift | Medium |
| Advisory-only diagnostics | `vouchreel/render.py` (`diagnose`), `vouchreel/cli.py` | Regressions can ship silently | Medium |
| No end-to-end render test; FFmpeg path untested by pytest | `tests/` | Composition regressions caught only manually | High |
| Browser tests require installed Chrome | `tests/test_browser.py` | Environment-dependent test suite | Medium |
| No CI configuration | repository root (no `.github/`) | No automated gate | Medium |
| Global render constants not configurable per project | `vouchreel/render.py` (top-level constants) | Limits adaptation to other apps/formats | Medium |
| Brittle FFmpeg output parsing in validation | `vouchreel/render.py` (`validate_output`, `parse_duration`) | False failures across FFmpeg versions | Low |
| Unpinned upper dependency bounds | `pyproject.toml` | Reproducibility risk | Low |
| Windows-first font lookup | `vouchreel/render.py` (`font`) | Cross-platform fallback may differ from ASS font | Low |
| Partial artifacts left after a failed render; rerun needs manual cleanup | `vouchreel/cli.py` | Operational friction | Low |
| Overlay assumes top-level document and native dialog | `vouchreel/effects.py` | No iframe/shadow/custom-modal support | Medium |

---

## 11. Opportunities for DF-06

These are opportunities, not commitments. Each maps to a gap above and can be built on the current architecture.

1. **Measurement first.** Extend `visual-report.json` with static seconds inside scenes, motion coverage, emphasis coverage (scenes with zoom > 1 and target inside crop), caption blank time and outcome coverage. No output change; creates a baseline to judge later work. (`vouchreel/render.py`, `diagnose`.)
2. **Intra-scene camera motion.** Allow a shot to move during a scene (slow push-in, settle, reframe) with per-step and global easing options, keeping "hold" as the default. (`camera_keyframes`, `ease_expression`.)
3. **Outcome-aware framing.** Record post-action target geometry and assertion target boxes, then optionally frame the outcome (updated metric, toast, filtered list) after the interaction. Add an optional `focus`/`outcome_selector` to the workflow schema. (`vouchreel/browser.py`, `vouchreel/events.py`, `vouchreel/config.py`, `vouchreel/render.py`.)
4. **Pacing policy.** Detect and cap long static intervals, shorten pauses that exceed reading need, extend caption hold to the next scene, and add a "reading dwell then move" rule. (`hold_scenes`, new pacing function in `render.py`.)
5. **Story beats.** Group steps into chapters/beats with their own framing and transition policy, avoid duplicate chapter headings, and support an outcome beat after an interaction. (`config.py`, `render.py`.)
6. **Emphasis toolkit.** Optional post-production focus (dim outside the target), callout arrows/labels, and assertion-driven badges, built as small renderer-side drawing steps. (`render.py`.)
7. **Captured semantics.** Add an optional per-step accessibility/DOM summary and text content of the target into the event stream so captions or emphasis can be derived rather than only authored. (`browser.py`.)
8. **Application framing policy.** Per-step "context" vs "detail" framing, app-region awareness via explored element clustering, and safe areas for toasts. (`render.py`, `browser.py` exploration output.)
9. **Transition variety.** Per-scene transition choice and caption cross-fades, still within the single ASS/zoompan pipeline. (`config.py`, `render.py`.)
10. **Second-application validation.** Prove independence with another local sample app (different layout, a non-`<dialog>` modal, a custom widget), documenting what the adapters assume. (`examples/`, `docs/`.)
11. **Test hardening.** Numeric tests for the camera expression (evaluate the same piecewise function in Python and compare), golden ASS snapshots, an FFmpeg-guarded end-to-end render test on a tiny synthetic capture, and a test for `validate_output`. (`tests/`.)
12. **Diagnostics as gates.** Optional strict mode that fails a render on caption overflow, out-of-crop targets or excessive static time. (`cli.py`, `render.py`.)

Out of scope for this architecture unless explicitly authorised: audio narration, multi-tab stories, model-based visual review, and plugin discovery. They are listed as pending in `PLAN.md`.

---

## 12. Recommended implementation sequence

Sequenced to reduce risk, keep the current output as the default, and make every change measurable. No step is authorised by this audit.

1. **Instrumentation and baselines (lowest risk).** Add static/motion/emphasis/caption metrics to `visual-report.json`; snapshot the current Relay values. Re-run the 33 tests. Exit criterion: the report quantifies today's gaps without changing the video.
2. **Outcome data capture.** Emit post-action geometry and assertion target boxes; add optional DOM text/role. Keep the renderer behaviour unchanged until step 3. Exit criterion: event fixtures contain outcome boxes for every Relay step.
3. **Intra-scene motion model.** Extend the shot/keyframe generation with an opt-in per-scene motion policy (push-in/settle/hold), defaulting to today's hold. Add numeric unit tests for the generated expressions. Exit criterion: identical output with the default; visibly better motion when enabled.
4. **Outcome framing.** Add `focus`/`outcome_selector` (or an automatic post-action target) and frame the changed outcome after the action. Exit criterion: metric/toast/filter outcomes are framed in the Relay run.
5. **Pacing policy.** Cap or redistribute long static intervals, extend caption hold, and align dwell to reading time. Exit criterion: static seconds and caption blank time drop, with no reading-pace warnings.
6. **Story structure and emphasis polish.** Chapter/beat grouping, duplicate-heading cleanup, transition variety, optional focus/callout drawing.
7. **Independence validation.** Add a second local sample app and a short documented workflow; record which assumptions break.
8. **Quality gate.** FFmpeg-guarded end-to-end test, golden ASS/camera tests, optional strict diagnostics. Only then consider CI.

Each step should be reviewed against a before/after Relay render and the extended visual report, and each should preserve the existing default behaviour until explicitly changed.

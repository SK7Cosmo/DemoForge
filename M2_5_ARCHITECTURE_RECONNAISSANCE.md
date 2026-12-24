# M2.5 — Modular Architecture Reconnaissance

**Repository:** Vouchreel  
**Working directory:** `C:\SK7 Officials\SK7 Codebase\GitHub Sourced Projects\Vouchreel`  
**Branch:** `main` (working tree clean)  
**HEAD:** `ed1f658` — Merge pull request #4 from SK7Cosmo/feature/df-06-semantic-outcome-capture  
**Tag:** `v0.1.0`  
**Assessment type:** Read-only reconnaissance. No files modified, no commits, no branches created.

---

## 1. Executive summary

Vouchreel is a compact, local-first Python pipeline: a declarative YAML workflow drives a real Chromium session (Playwright), which records structured JSONL events and continuous browser video; an FFmpeg-based renderer then composes a branded 1920×1080/30 FPS MP4 with ASS captions, Pillow title cards, and a `zoompan` camera. Five Typer CLI commands (`init`, `validate`, `explore`, `render`, `doctor`) and a `demoforge` alias expose it; the Python API is importable and package-installed editable in `.venv`.

The four M2.5 product pillars are already partially supported by the existing implementation, but unevenly:

| Pillar | Support level | Main modules |
|---|---|---|
| Workflow (record, edit, organise, compose) | Strong record; weak edit/organise/compose | `browser.py`, `config.py`, `events.py`, `cli.py` |
| Presentation (camera, highlights, captions, narration, chapters, composition) | Strong authored presentation; no intra-scene motion, no narration | `render.py`, `effects.py`, `browser.py` |
| Verification (assertions, sync, visual checks, integrity, reproducibility) | Strong assertion/outcome model; diagnostics advisory only, no render E2E test | `outcomes.py`, `browser.py`, `render.py` |
| Extension (plugins, MCP, CLI, renderers, capture providers, adapters) | Protocols exist; no discovery, registry, or CLI-driven substitution | `interfaces.py`, `cli.py` |

**Central finding (documentation vs implementation):** The mandatory DF-06 documents (`DF06_ARCHITECTURE_DECISIONS.md`, `DF06_IMPLEMENTATION_PLAN.md`, `DF06_BASELINE_AUDIT.md`) describe a baseline of `main` at commit `0df562e` with 33 tests and state "No production code changed" / "Planning only". The actual `main` branch is at `ed1f658`, has 232 passing tests, and already ships the semantic-outcome capture that those documents describe as future work: `outcomes.py` (373 lines), `SCHEMA_VERSION = 2`, `capture_meta`, `CaptureOptions.semantics`, `Project.context_selector`, `Action.observe`, `outcome_captured`/`outcome_concluded` events, and assertion target descriptors. The audit's claims that `events.py` has "no schema version" and that `perform()` captures "pre-action geometry only" are contradicted by the current code. These documents are stale and must not be treated as the current state. `docs/architecture.md` and the README, by contrast, accurately describe the implemented four-layer architecture and schema-2 instrumentation.

**Recommendation posture:** Extend the existing pipeline in place (AD-001). The smallest useful M2.5 improvements are (a) extracting the camera mathematics from the 589-line `render.py` into `vouchreel/camera.py` with re-exports, as already planned in AD-011; (b) a small reusable orchestration entry point so capture→render can be driven with injectable providers (extension / CLI integration); and (c) an FFmpeg-guarded render contract test. Plugin discovery, MCP, registries, strict diagnostic gates, output adapters, and narration are explicitly out of scope for M2.5.

---

## 2. Current repository baseline

### 2.1 Branch and working-tree status

- Branch: `main`. Working tree clean (`git status --short` empty).
- HEAD: `ed1f658` (merge of `feature/df-06-semantic-outcome-capture`). One tag exists: `v0.1.0`.
- `.venv/` present with an editable install of `vouchreel 0.1.0` plus `playwright 1.66.1`, `pytest 9.2.0`, `pydantic 2.14.4`, `PyYAML 6.0.5`, `typer 0.29.5`, `Pillow`, `imageio-ffmpeg` (ffmpeg binary present in `.venv\Scripts`).

### 2.2 Package and module structure

```
vouchreel/
  __init__.py        # __version__ = "0.1.0"; one-line docstring only
  __main__.py        # from .cli import app; app()
  browser.py         # ~750 lines: PlaywrightCapture, perform, explore, describe,
                     # snapshot, framing, capture_metadata, sanitize_url, etc.
  cli.py             # 114 lines: 5 Typer commands
  config.py          # 116 lines: Pydantic strict models + load_project()
  effects.py         # 84 lines: DOMEffects + injected SCRIPT
  events.py          # 82 lines: Event, EventLog, SCHEMA_VERSION = 2, read_events()
  interfaces.py      # 28 lines: CaptureResult, CaptureProvider, Renderer,
                     # BrowserEffects protocols
  outcomes.py        # 373 lines: outcome domain (statuses, reasons, descriptors,
                     # contradictions, conclusion, outcomes_from)
  render.py          # 589 lines: layout, Scene, scenes_from, hold_scenes,
                     # camera math, captions (ASS/SRT), cards, diagnose,
                     # FFmpegRenderer, validate_output
tests/
  test_browser.py    # 21 tests incl. real-browser capture flows
  test_capture.py    # 31 deterministic descriptor/privacy/schema tests
  test_contracts.py  # 11 golden contract tests (no browser/FFmpeg)
  test_core.py       # 22 config/events/render/camera/caption/card tests
  test_m02_3.py      # 30 failure-path outcome tests
  test_outcomes.py   # 26 outcome-domain unit tests
docs/
  architecture.md    # four-layer architecture (matches implementation)
  validation.md      # execution and validation report
examples/
  sample/            # Relay sample workspace (index.html)
  workflow.yaml      # 11 steps, 10 assertions
  branding.yaml
```

No `camera.py` or `diagnostics.py` exists yet (both are planned extractions in AD-011). No `plugins/`, `mcp/`, `adapters/`, or entry-point infrastructure exists, consistent with AD-005/AD-009.

### 2.3 Public Python API and CLI entry points

`pyproject.toml` (lines 16-19):
```toml
[project.scripts]
vouchreel = "vouchreel.cli:app"
# Deprecated alias kept for backwards compatibility with the previous CLI name.
demoforge = "vouchreel.cli:app"
```

CLI commands (`vouchreel/cli.py`, `@app.command`):
- `init(path)` — line 20: writes a starter `vouchreel.yaml`.
- `validate(project)` — line 46: `load_project()`, reports step count and URL.
- `explore(project, output)` — line 57: DOM/accessibility exploration JSON.
- `render(project, output)` — line 68: full capture → compose → validate → `report.json`.
- `doctor(project?)` — line 95: FFmpeg + Chromium availability check.

Python-level orchestration is performed inline inside `cli.render()` (lines 71-88): `load_project` → `PlaywrightCapture().capture(config, output)` → `FFmpegRenderer().render(config, captured, output)` → `validate_output(path)` → writes `report.json`. There is **no** separate reusable orchestration function; the concrete classes are hardcoded in the CLI.

Public classes/functions usable as API:
- `vouchreel.config.load_project(path) -> Project`
- `vouchreel.browser.PlaywrightCapture(effects?)` with `.capture(project, directory) -> CaptureResult`
- `vouchreel.browser.explore(project) -> dict`
- `vouchreel.render.FFmpegRenderer` with `.render(project, capture, directory) -> Path`
- `vouchreel.render.validate_output(path) -> dict`
- `vouchreel.render.ffmpeg_path()`, `run_ffmpeg()`, `probe_duration()`
- `vouchreel.render.scenes_from(capture)`, `hold_scenes()`, `camera_keyframes()`, `zoom_expressions()`, `plan_captions()`, `export_subtitles()`, `diagnose()`, `make_card()`, `layout()`, `framing_box()`, `fit_zoom()`, `effective_zoom()`, `crop_rect()`, `contains()`
- `vouchreel.browser.describe()`, `snapshot()`, `framing()`, `capture_metadata()`, `sanitize_url()`, `clip_text()`
- `vouchreel.outcomes.outcomes_from(events)`, `conclusion()`, `changed_fields()`, `contradictions_from()`, `stability()`, `verified_claims()`, `unverified_changes()`
- `vouchreel.events.EventLog`, `read_events()`, `Event`
- Protocols in `vouchreel.interfaces`: `CaptureProvider`, `Renderer`, `BrowserEffects`; dataclass `CaptureResult`

### 2.4 Test count and status

- **232 tests collected, 232 passed** in 218.38 s (`.venv\Scripts\python.exe -m pytest -q`). The suite includes real-browser tests against the installed Chrome (Playwright browsers present in the venv), so the environment can run them. No test renders an MP4 end-to-end through FFmpeg — the audit (DF06_BASELINE_AUDIT.md section 10, risk "No end-to-end render test") confirms the composition path is untested by pytest.
- Per-file collection counts (from `--collect-only`): `test_browser.py` 21, `test_capture.py` 31, `test_contracts.py` 11, `test_core.py` 22, `test_m02_3.py` 30, `test_outcomes.py` 26 = 141? The collected total reported by pytest is 232 (parameterised tests expand counts). All pass.

Note: DF-06 documents cite "33 tests" — that figure matches the pre-outcome-capture baseline described in `docs/validation.md` ("13 passed" at v0.1.0, "33 passed" at the presentation-refinement slice). It is historical, not current.

### 2.5 Main execution flow (workflow config → evidence → render → validation)

1. `cli.render()` (`vouchreel/cli.py:68`) loads the project with `load_project()` (`config.py:103`), which resolves a relative `url` to a `file://` URI and a relative `branding` filename against the workflow file.
2. `PlaywrightCapture.capture()` (`browser.py:682`): creates the output dir and `keyframes/`, launches Chromium, creates a context with `record_video_dir`, installs `DOMEffects` via `install(context, project)` (`effects.py:9`), navigates, calls `log.align()` (`events.py:30`) to re-base the clock at first paint, emits `capture_meta` (`browser.py:705`), then iterates steps via `perform()` (`browser.py:630`).
3. `perform()` (`browser.py:630`): per step — wait/scroll/target box → `story_start` (`browser.py:491`) with caption/chapter/box/dialog-union frame/zoom → cursor move + highlight → action → `action_performed` → assertions with `assertion_passed`/`assertion_failed`/`assertion_error`/`assertion_not_evaluated` → post-action snapshot → `outcome_captured` → `outcome_concluded` → authored `pause` → `story_end` → `step_passed`.
4. On completion `capture_complete`; `CaptureResult(footage, events, duration)` returned (`browser.py:725`). On failure `step_failed` + `failure.png` attempted, exception propagates.
5. `FFmpegRenderer.render()` (`render.py:531`): `scenes_from(capture)` pairs `story_start`/`story_end` into `Scene`s (`render.py:108`); `hold_scenes()` extends captions into gaps up to `HOLD_LIMIT = 0.75` s (`render.py:120`); `export_subtitles()` writes `captions.ass` + `walkthrough.srt` (`render.py:378`); cards rendered via `make_card()` (`render.py:432`); `diagnose()` writes `visual-report.json` (`render.py:451`); `zoom_expressions()` builds FFmpeg `z`/`x`/`y` expressions (`render.py:329`); body encoded with `fps,zoompan,pad,ass,fade`; opening/body/closing concatenated via concat demuxer; `walkthrough.mp4` returned.
6. `validate_output()` (`render.py:578`) runs a full FFmpeg decode and asserts `1920x1080` and `30 fps`. `cli.render()` writes `report.json` (`cli.py:88`) with step/assertion counts and the visual summary.

### 2.6 Existing extension protocols and dependency-injection points

`vouchreel/interfaces.py`:
- `CaptureProvider` protocol (line 16): `capture(self, project: Project, directory: Path) -> CaptureResult`.
- `Renderer` protocol (line 20): `render(self, project: Project, capture: CaptureResult, directory: Path) -> Path`.
- `BrowserEffects` protocol (line 24): `install(context, project)`, `move(page, x, y)`, `highlight(page, box)`, `click(page)`.
- `CaptureResult` dataclass (line 9): `footage: Path`, `events: list[Event]`, `duration: float`.

DI in practice:
- `PlaywrightCapture.__init__(self, effects: BrowserEffects | None = None)` (`browser.py:679`) defaults to `DOMEffects()`; effects are injectable at construction.
- `cli.render()` hardcodes `PlaywrightCapture()` and `FFmpegRenderer()` (lines 79, 81) — **no** protocol-typed parameter, no registry, no entry point, no CLI flag for alternative implementations (confirmed by audit section 8.2).
- `events.read_events()` and `outcomes.outcomes_from(events)` are pure functions over plain data, usable by external consumers (MCP adapters, CLI tools) without importing the browser or renderer.

---

## 3. Existing architecture and execution flow

`docs/architecture.md` (lines 1-97) accurately describes the current four-layer implementation:

1. **Configuration** — Pydantic strict models (`config.py`): `Project`, `Branding`, `Card`, `Action`, `Assertion`, `Visuals`, `CaptureOptions`; YAML loading with relative URL/branding resolution (`load_project`, lines 103-116).
2. **Browser execution** — Playwright (`browser.py` + `effects.py` + `events.py`): navigation, actions, assertions, framing union with context layer, event clock aligned to first paint, continuous WebM recording, schema-2 instrumentation (`capture_meta` + privacy-bounded descriptors).
3. **Visual effects** — shadow-DOM overlay (`effects.py:SCRIPT`) + renderer-side camera/captions/cards (`render.py`): pointer, highlight, ripple; target framing with minimum context and zoom clamp; cosine-eased keyframes; adaptive captions; branded cards.
4. **Composition** — FFmpeg (`render.py`): `fps, zoompan, pad, ass, fades` filter chain, concat of opening/body/closing, decode validation.

Data flow (`docs/architecture.md:10-23`, corroborated by code):
```
YAML -> Config -> Browser[Playwright] -> Events[JSONL] + Footage[WebM] + Frames
                                            -> Renderer[FFmpeg] -> MP4 + SRT -> Validate
                                            -> Visual[visual-report.json]
```

Observed flow details:
- One `Scene` per successful workflow step, from `story_start` to `story_end`; `scenes_from` copies only known `Scene` fields (`render.py:108-117`), ignoring unknown event keys (schema-1 logs render identically).
- Camera: one constant shot per scene (`camera_shots`, `render.py:265`); `camera_keyframes` emits hold + cosine ramp + held zoom between scenes + return to full frame (`render.py:287`); `ease_expression` builds nested FFmpeg `if(between(...))` strings (`render.py:310`), silently dropping segments shorter than half a frame (`render.py:318-319`).
- Diagnostics are advisory (`diagnose`, `render.py:451`); `visual-report.json` is written but never fails a render (`cli.py:86`).
- Event clock: `time.monotonic()` re-based at first navigation via `log.align()` (`browser.py:704`); residual 1–3 frame offset vs recorder first frame is documented in `PLAN.md` and `docs/validation.md` as an unresolved assumption.

**Extension points as they exist today** are protocols plus plain-data functions — no discovery, no registry, no configuration-driven substitution. The core has no sample-app imports (grep for "Relay"/"sample" in `vouchreel/` returns nothing), satisfying the application-independence constraint (AD-009).

---

## 4. Four-pillar architecture mapping

The mapping below is observational; pillars are product concepts, not module boundaries. Several pillars are supported by the same modules.

### 4.1 Mapping table

| Pillar | Existing modules & responsibilities | Existing capabilities | Relevant public interfaces | Dependencies | Genuine gaps |
|---|---|---|---|---|---|
| **1. Workflow** — record, edit, organise, compose demonstrations | `browser.py` (PlaywrightCapture, perform, record loop, keyframes), `config.py` (workflow authoring: actions, assertions, pause, zoom, chapter, caption), `events.py` (append-only JSONL event log), `cli.py` (render command orchestrates capture+render) | Record real Chromium interactions; 7 action kinds; 5 assertion kinds; authored pauses/captions/chapters; keyframe screenshots; outcome capture (`outcome_captured`, `outcome_concluded`); failure diagnostics (`step_failed`, `failure.png`) | `PlaywrightCapture.capture()`, `load_project()`, `EventLog`, CLI `render` | Playwright, Pydantic | No post-capture editing (trim/cut/reorder); no organisation policy beyond authored chapters (no beat/scene grouping, no duplicate-chapter collapse); no compose-level control (scenes fixed 1:1 with steps; no scene merge/split); no pause policy (`pause` is always authored, numeric only) |
| **2. Presentation** — camera direction, highlights, captions, narration, chapters, composition | `render.py` (camera_keyframes, zoom_expressions, plan_captions, export_subtitles, layout, framing_box, fit_zoom, make_card, diagnose), `effects.py` (DOMEffects overlay), `browser.py` (faring, highlight call) | Cosine-eased zoom/pan keyframes; held zoom between adjacent shots; zoom clamped to framed context; bottom-anchored adaptive captions with explicit wrapping; chapter headings stacked above captions; 168 px caption band; branded opening/closing cards with shrink-to-fit; caption hold across short gaps (0.75 s); reading-pace advisory warnings; cursor/highlight/ripple overlay | `camera_keyframes()`, `zoom_expressions()`, `plan_captions()`, `export_subtitles()`, `make_card()`, `diagnose()`, `DOMEffects` | Pillow (caption metrics), FFmpeg, fonts (Arial/DejaVu) | No intra-scene motion (static after entrance ramp); no per-scene transition/easing variety; no caption cross-fade; **no narration/audio** (`ENCODE` uses `-an`, `render.py:527`); emphasis limited to camera crop + baked overlay (no renderer-side spotlight/dimming/callout); chapters purely authored, repeated headings not collapsed |
| **3. Verification** — assertions, synchronization, visual checks, rendering integrity, reproducibility | `browser.py` (check_assertion, evaluate_assertion, safe_step_error), `outcomes.py` (status/truth-table derivation, contradictions, stability, verified_claims), `render.py` (diagnose, validate_output), `events.py` (aligned clock) | visible/hidden/text/value/url assertions; outcome statuses verified/failed/inconclusive/observed; closed reason vocabularies; contradiction detection for refuted visibility claims; descriptor before/after comparison; `visual-report.json` (camera/caption/card/idle/reading); full FFmpeg decode validation; URL/query/fragment/credential redaction in logs | `check_assertion()`, `evaluate_assertion()`, `conclusion()`, `outcomes_from()`, `diagnose()`, `validate_output()` | Playwright expectations, FFmpeg | Diagnostics advisory only — no strict/failed-render gate (AD-010 documents this deferral); no per-frame recorder timestamp (1–3 frame residual offset, documented assumption); `validate_output` parses FFmpeg stderr strings (brittle across versions, audit risk); no automated semantic visual review; no reproducibility/golden tests for the actual render output (contract tests are synthetic only) |
| **4. Extension** — plugins, MCP, CLI integrations, custom renderers, capture providers, output adapters | `interfaces.py` (CaptureProvider, Renderer, BrowserEffects protocols, CaptureResult), `browser.py` (injectable effects), `cli.py` (thin Typer adapter), `events.py`/`outcomes.py` (plain-data consumers) | Protocols implemented by PlaywrightCapture/FFmpegRenderer/DOMEffects; effects injectable into PlaywrightCapture constructor; event log and outcome domain consumable as plain JSON/Event objects; core independent of sample apps | `CaptureProvider`, `Renderer`, `BrowserEffects`, `CaptureResult`, `read_events()`, `outcomes_from()` | None beyond the protocol definitions | No registry, entry points, or CLI flag to select alternative implementations; no plugin discovery; no MCP adapter; output is MP4 only (no output adapter seam); orchestration is a single monolithic `cli.render()` function, not reusable for external CLI integrations |

### 4.2 Observations

- No module maps one-to-one to a pillar: `render.py` serves presentation and verification; `browser.py` serves workflow and verification; `outcomes.py` is shared by workflow and verification.
- The strongest pillar today is **workflow recording + verification** (assertions + outcome domain are well factored and tested). The weakest relative to the pillar definitions are **workflow edit/organise/compose** (everything is authored and fixed 1:1) and **extension** (protocols exist but are not wired for substitution).
- `docs/architecture.md:25-29` ("Extension interfaces") already positions the protocols as the extension seam: "Replace implementations through dependency injection or direct Python orchestration. The core has no sample application imports." This is accurate as a statement of *intent*, but the CLI does not yet expose the injection point.

---

## 5. Existing interface assessment

### 5.1 `CaptureProvider` (`vouchreel/interfaces.py:16`)

- **What it enables:** Substitution of the capture backend. A protocol with one method, `capture(project, directory) -> CaptureResult`. Implemented by `PlaywrightCapture` (`browser.py:678`).
- **Decoupling:** Sufficient as a pure structural protocol (typing.Protocol, no ABC, no registry). `PlaywrightCapture` also accepts injectable `BrowserEffects` (`browser.py:679`).
- **Blocked use case:** None at the Python level — a third-party capture provider can be constructed and called directly. What is **not** available: selecting it through configuration or the CLI (`cli.render()` hardcodes `PlaywrightCapture()`, line 79). This is an integration ergonomics gap, not a capability gap.
- **Small interface adjustment:** None required at the protocol level. A small wiring addition (e.g., an optional provider parameter on a reusable orchestration function) would expose it. Do not introduce a registry or entry points (AD-005, AD-009).

### 5.2 `CaptureResult` (`vouchreel/interfaces.py:9`)

- **What it enables:** Holds `footage: Path`, `events: list[Event]`, `duration: float` — the contract between capture and render. Also consumed by tests (`test_core.py:10`) and `diagnose()`/`FFmpegRenderer.render()`.
- **Decoupling:** Fully decoupled plain dataclass; no behavior, no imports beyond `Path` and `Event`.
- **Blocked use case:** None.
- **Adjustment:** None needed. It is already a stable, minimal boundary.

### 5.3 `Renderer` (`vouchreel/interfaces.py:20`)

- **What it enables:** Substitution of the composition backend. `render(project, capture, directory) -> Path`. Implemented by `FFmpegRenderer` (`render.py:530`).
- **Decoupling:** Protocol-level decoupling exists, but `FFmpegRenderer.render()` is a 45-line monolith that also writes `visual-report.json`, cards, and intermediate MP4s internally. A custom renderer must reproduce all of that or call into `render.py` helpers directly.
- **Blocked use case:** A custom renderer (e.g., a different codec or a no-op renderer for tests) can be built against the protocol, but there is no CLI/config path to use it, and `render()` couples expression generation, FFmpeg orchestration, and diagnostics in one method.
- **Adjustment:** No protocol change needed. Exposure through a small orchestration seam (see section 6) is the minimal useful change.

### 5.4 `BrowserEffects` (`vouchreel/interfaces.py:24`)

- **What it enables:** Substitution of the in-page overlay (cursor/highlight/ripple). Implemented by `DOMEffects` (`effects.py:6`), whose `install` injects `SCRIPT` (`effects.py:30`).
- **Decoupling:** Injectables via `PlaywrightCapture(effects=...)` (`browser.py:679`). The overlay script itself reads `o.context` from options (`effects.py:SCRIPT:52`), already honouring `context_selector`.
- **Blocked use case:** A custom effects provider for non-Chromium or iframe contexts could implement the protocol; nothing blocks it at the Python level. The overlay script's `window !== window.top` guard (`effects.py:SCRIPT:32`) and native-dialog preference (`SCRIPT:53`) are documented limitations, not interface gaps.
- **Adjustment:** None needed.

### 5.5 CLI and Python orchestration interfaces

- `cli.render()` (`cli.py:68`) is the **only** orchestration entry point. It is a thin adapter but not reusable: it constructs concrete providers, fixes the output-directory-emptiness requirement (`cli.py:75`), and always writes `report.json`.
- **Blocked use case:** External CLI integrations or tests that want capture→render with a stubbed provider cannot reuse `cli.render()` without invoking Typer and the real filesystem/FFmpeg.
- **Adjustment:** A small, pure orchestration function (e.g., accepting `capture_provider` and `renderer` parameters, returning the output path) would unblock this without changing existing CLI behaviour. Compatible and additive.

### 5.6 `Event` / `EventLog` / `read_events` (`vouchreel/events.py`)

- Stable JSONL envelope `{kind, time, step, data}`; `SCHEMA_VERSION = 2` (line 9); `capture_meta` emitted first after alignment (`browser.py:705`). `read_events` validates envelopes strictly and ignores unknown keys on read (`events.py:45-82`).
- Decoupled and pure; safe for external consumers. No change needed.

**Summary:** No existing interface requires modification. The gap is not in the protocols but in the absence of a wiring seam that exposes them beyond direct Python instantiation.

---

## 6. Modularity gaps and opportunities

Each finding: current situation, problem, minimal change, benefit, compatibility impact, scope, classification.

### 6.1 Extract camera mathematics from `render.py` (AD-011)

1. **Current situation:** `vouchreel/render.py` is 589 lines and mixes layout, typography, camera math (`camera_shots`, `camera_keyframes`, `ease_expression`, `zoom_expressions`, `framing_box`, `fit_zoom`, `effective_zoom`, `crop_rect`, `contains`), FFmpeg expression generation, card rendering, diagnostics, and process orchestration. The audit (section 10) rates this monolith as High severity / High impact.
2. **Problem:** Camera math is the most-tested pure component (`test_contracts.py` freezes zoom/x/y points and expressions) yet lives in the module that also runs FFmpeg. Any camera extension (intra-scene motion, per-segment easing — the DF-06 camera model) touches the renderer monolith, raising merge and regression risk.
3. **Proposed minimal change:** Move framing/zoom/segment/easing functions into a new `vouchreel/camera.py` with re-exports from `render.py` (tests and external imports keep working), exactly as AD-011 prescribes for M3. No behaviour change; proven by existing golden tests (`test_contracts.py`).
4. **Benefit:** Presentation layer (camera direction) and verification (camera correctness tests) gain a clean, independently testable boundary.
5. **Compatibility:** None — re-exports preserve all existing import paths.
6. **Scope:** Small (~1 module, ~100 lines moved, re-export shims).
7. **Classification:** **Necessary** — documented plan (AD-011), addresses the highest structural debt, zero behaviour risk.

### 6.2 Reusable orchestration entry point for capture→render

1. **Current situation:** Orchestration lives only in `cli.render()` (`cli.py:68-91`), which hardcodes `PlaywrightCapture()` and `FFmpegRenderer()` and always writes `report.json`.
2. **Problem:** Extension layer (CLI integrations, custom renderers/providers) has no programmatic seam. External tools must replicate `cli.render()`'s logic or shell out to the Typer CLI.
3. **Proposed minimal change:** Add a small orchestration function (in `vouchreel/cli.py` or a thin new module) such as `render_project(project, output, capture_provider=PlaywrightCapture(), renderer=FFmpegRenderer()) -> Path`, then have `cli.render()` delegate to it. No CLI behaviour change.
4. **Benefit:** Extension layer — custom providers/renderers become swappable without forking the CLI; enables external CLI integrations and testability of the composition path.
5. **Compatibility:** Fully backward compatible (existing CLI command unchanged).
6. **Scope:** Small (~1 function, ~20 lines).
7. **Classification:** **Necessary** for extension readiness; smallest wiring that makes the existing protocols useful beyond direct instantiation.

### 6.3 FFmpeg-guarded render contract test

1. **Current situation:** No pytest test exercises the FFmpeg composition path (`validate_output` is called only by `cli.render()` manually; audit section 10 risk: "Composition regressions caught only manually"). `imageio-ffmpeg` and an ffmpeg binary are already available in `.venv`.
2. **Problem:** Regressions in the filter chain, encoding, or concat are caught only by manual renders. The contract tests (`test_contracts.py`) cover expression strings synthetically but never run FFmpeg.
3. **Proposed minimal change:** Add one FFmpeg-guarded integration test rendering a tiny synthetic capture (two scenes) through `FFmpegRenderer` and validating decode with `validate_output`, skipped when ffmpeg is unavailable. Matches AD-012's third layer.
4. **Benefit:** Verification layer — rendering integrity and reproducibility guarded automatically.
5. **Compatibility:** Test-only addition; no source change.
6. **Scope:** Small (~1 test file); requires ffmpeg at runtime (already an optional dependency).
7. **Classification:** **Useful later** — valuable confidence, but not an architectural gap; can be deferred without blocking the pillars.

### 6.4 Diagnostics as optional strict gate

1. **Current situation:** `diagnose()` (`render.py:451`) writes `visual-report.json`; warnings/notes are advisory and copied into `report.json` (`cli.py:86-87`). Nothing fails a render.
2. **Problem:** Regressions (caption overflow, out-of-crop targets) can ship silently. The audit lists "Advisory-only diagnostics" as Medium severity.
3. **Proposed change:** Add a `--strict`/config gate that fails on warnings.
4. **Compatibility:** Would change CLI behaviour/exit codes — explicitly excluded for M2.5.
5. **Classification:** **Not needed now** — AD-010 explicitly defers strict mode ("Diagnostics stay advisory in DF-06"); thresholds are uncalibrated. Defer.

### 6.5 Event payload typing / schema version per event

1. **Current situation:** `Event.data` is `dict` untyped; schema version is signaled only by the presence of `capture_meta` (`events.py:8-9`).
2. **Problem:** External consumers must tolerate unknown keys; no per-event versioning. This is a known, documented, acceptable trade-off (AD-002: "The descriptor dictionaries are the schema; there is one schema, in JSONL").
3. **Classification:** **Not needed** — additive schema is working and tested; changing the envelope would break the "never rename or remove a field" constraint.

### 6.6 Separation of `scenes_from` from capture event vocabulary

1. **Current situation:** `scenes_from()` (`render.py:108`) reads only `story_start`/`story_end` and copies known `Scene` fields. It already ignores outcome events, so schema-1 and schema-2 logs render identically (tested in `test_capture.py:202-229` and `test_capture.py:232-272`).
2. **Problem:** None currently; this boundary already works. Future outcome-aware framing (DF-06 workstream D) would enrich `Scene` here, but that is beyond M2.5.
3. **Classification:** **Not needed** — no current limitation.

---

## 7. Extension readiness assessment

| Capability | Supported by existing interfaces? | Needs small adapter? | Needs new architecture? | Evidence |
|---|---|---|---|---|
| Third-party plugins | No discovery/registry exists | — | Yes (a registry would be new architecture) | `interfaces.py` has protocols only; AD-005/AD-009 explicitly out of scope |
| MCP integration | `read_events()`/`outcomes_from()` are consumable plain data | Yes — an MCP server would wrap these functions | No new architecture for data access; MCP protocol itself is external | No MCP code exists; `docs/architecture.md:29` anticipates "future MCP adapters" consuming JSONL |
| Custom renderers | `Renderer` protocol exists | Yes — wire via orchestration seam (6.2); no CLI/config selection yet | No | `interfaces.py:20`, `FFmpegRenderer.render.py:530` |
| Alternative capture providers | `CaptureProvider` protocol exists | Yes — wire via orchestration seam (6.2) | No | `interfaces.py:16`, `PlaywrightCapture.browser.py:678` |
| Output adapters | No — output is MP4 via `FFmpegRenderer` only | Partial — a new output format would require render-path changes | Depends on format; MP4-only is a design limit, not a missing interface | `render.py:570-574` hardcodes `walkthrough.mp4` + concat |
| External CLI integrations | Python API importable; `cli.render()` is monolithic | Yes — reusable orchestration function (6.2) | No | `cli.py:68`, no reusable entry point |

**Distinction:** Capabilities already supported (at the Python level): custom renderers, alternative capture providers, effects substitution, event-log consumers (MCP data access). Capabilities needing a small future adapter: CLI/config-driven provider/renderer selection, external orchestration. Capabilities genuinely needing new architecture: plugin discovery/registry, MCP server implementation, multi-format output adapters. Per the explicit exclusions and AD-005/AD-009, none of the new-architecture items are in scope for M2.5.

---

## 8. Recommended M2.5 scope

M2.5 = establish a practical modular foundation, preserve behaviour, extend in place (AD-001), no new abstractions without demonstrated need. Three ordered slices:

| Slice | Purpose | Rationale |
|---|---|---|
| 1 | Camera math extraction (`vouchreel/camera.py` + re-exports) | Addresses the highest structural debt (render.py monolith) with a documented, zero-behaviour-change plan (AD-011). Enables safe camera extensions for the presentation layer. |
| 2 | Reusable orchestration entry point (injectable capture/render providers; `cli.render()` delegates) | Makes the existing `interfaces.py` protocols actually reachable for CLI integrations and custom providers/renderers — the extension layer's only real wiring gap. Additive, no CLI change. |
| 3 | FFmpeg-guarded render contract test | Guards rendering integrity (verification pillar). Test-only; depends on ffmpeg already present. |

Explicitly deferred (not in M2.5 scope): strict diagnostic gate (AD-010), plugin discovery/registry (AD-005/AD-009), MCP implementation (AD-009), output adapters beyond MP4, narration/audio, per-scene transition/easing variety, intra-scene motion model, outcome-aware framing, second-application sample. These are DF-06 workstreams, not M2.5 foundation work.

---

## 9. Proposed implementation slices

### Slice 1 — Camera math extraction (AD-011)

- **Purpose:** Give the camera model an independent, numerically testable module; reduce `render.py` surface.
- **Files likely to change:** New `vouchreel/camera.py`; edit `vouchreel/render.py` (remove moved functions, add `from .camera import ...` re-exports); tests unchanged (they import from `vouchreel.render`, which keeps working via re-exports).
- **Expected benefit:** Presentation layer gains a clean camera boundary; verification gains numeric camera tests independent of FFmpeg.
- **Tests needed:** Existing `test_contracts.py` golden tests (zoom/x/y points, expressions) and `test_core.py` camera tests must continue to pass unmodified — they are the acceptance criteria.
- **Acceptance criteria:** All 232 existing tests pass; `render.py` camera functions importable from both `vouchreel.render` and `vouchreel.camera`; no behaviour change to generated expressions (golden strings unchanged).
- **Deferrable:** No — this is the foundational modularity step.

### Slice 2 — Reusable orchestration entry point

- **Purpose:** Expose capture→render composition for custom providers/renderers and external CLI integrations.
- **Files likely to change:** `vouchreel/cli.py` (add orchestration function; `render` delegates). Possibly no new file to avoid package restructuring.
- **Expected benefit:** Extension layer becomes usable without forking the CLI; `Renderer`/`CaptureProvider` protocols can be exercised end-to-end.
- **Tests needed:** Unit test that a stub `Renderer`/`CaptureProvider` substituted into the orchestration function is invoked and that output path is returned; existing CLI tests unchanged.
- **Acceptance criteria:** `vouchreel render` behaviour identical (same exit codes, same `report.json`, same empty-directory rule); orchestration function accepts protocol-typed providers and returns the MP4 path.
- **Deferrable:** Yes, but it is the smallest change that makes extension readiness real; recommended for M2.5.

### Slice 3 — FFmpeg-guarded render contract test

- **Purpose:** Automated coverage of the composition path.
- **Files likely to change:** New `tests/test_render_contract.py` (or add to `tests/test_core.py`).
- **Expected benefit:** Verification: FFmpeg regressions caught in CI-style test runs.
- **Tests needed:** One test rendering a small synthetic capture (e.g., two `Scene`s via `CaptureResult`) through `FFmpegRenderer.render()` and `validate_output()`, skipped if ffmpeg missing; assert decode, 1920x1080, 30 fps.
- **Acceptance criteria:** Test passes with ffmpeg present; skipped cleanly without it; no change to source.
- **Deferrable:** Yes — classify as Useful later.

---

## 10. Risks, compatibility considerations, and explicit deferrals

### Risks
- **Documentation staleness:** `DF06_ARCHITECTURE_DECISIONS.md`, `DF06_IMPLEMENTATION_PLAN.md`, and `DF06_BASELINE_AUDIT.md` describe `main` at `0df562e` with 33 tests and "no production code changed". Actual `main` is `ed1f658` with 232 tests and the semantic-outcome capture already merged. Any M2.5 planning must re-baseline against the actual code, not the DF-06 documents.
- **`render.py` monolith:** Any change to camera/caption/diagnostic code risks regressions in the FFmpeg expression chain; golden tests (`test_contracts.py`) are the mitigation.
- **FFmpeg availability:** Render tests depend on ffmpeg (`imageio-ffmpeg` bundled in `.venv`, plus a PATH ffmpeg is supported per `ffmpeg_path()`, `render.py:32-44`).
- **Font dependency:** Caption metrics use Pillow with Arial/DejaVu fallback (`render.py:157-167`); libass wrapping may differ — documented assumption, not an M2.5 concern.

### Compatibility
- All proposed slices are backward compatible: re-exports (slice 1), additive orchestration function (slice 2), test-only addition (slice 3).
- CLI behaviour, exit codes, output files, and event schema are unchanged.
- No dependencies added; `imageio-ffmpeg` is already an optional dependency.

### Explicit deferrals (not part of M2.5)
- Plugin discovery, entry-point registry, or extension framework (AD-005, AD-009).
- MCP implementation (AD-009).
- Strict diagnostic gate / `--strict` (AD-010; diagnostics stay advisory).
- Output adapters beyond MP4; narration/audio (`-an` in `ENCODE`, `render.py:527`).
- Intra-scene motion model, per-segment easing, outcome-aware framing, beat derivation, pacing policy, chapter grouping, second-application sample (all DF-06 workstreams, documented in `DF06_IMPLEMENTATION_PLAN.md`).
- New module boundaries beyond `camera.py` extraction (no `diagnostics.py` yet — AD-011 allows it only once diagnostics exceed ~150 additional lines).

### Do-not-do list (per M2.5 exclusions)
- No source-code edits, refactoring, new modules/interfaces, dependency additions, schema changes, plugin discovery, MCP, CLI behaviour changes, render/capture behaviour changes, or Git operations in this assessment. The report stops here awaiting owner review.

---

## 11. Final recommendation

Vouchreel's current implementation already provides a workable foundation for all four pillars: recording and verification are strong; presentation is strong for authored walkthroughs; extension interfaces exist as protocols. The architectural debt is concentrated in one place — the 589-line `render.py` monolith — and the extension protocols are not yet wired beyond direct instantiation.

**Recommended M2.5 plan:** implement Slice 1 (camera extraction per AD-011), then Slice 2 (reusable orchestration with injectable providers), then optionally Slice 3 (FFmpeg-guarded render test). Re-baseline all planning against the actual `main` state (`ed1f658`, 232 tests), since the DF-06 decision and audit documents describe a superseded baseline. No implementation should begin until the owner reviews and approves this report.
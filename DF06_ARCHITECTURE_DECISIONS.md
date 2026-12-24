# DF-06 Architecture Decisions

**Phase:** DF-06 Visual Intelligence & Storytelling Refinement
**Branch:** `feature/df-06-visual-intelligence`
**Companion document:** `DF06_IMPLEMENTATION_PLAN.md`
**Status:** Proposed. Not approved. No production code changed.

This record captures the decisions that shape the DF-06 plan, the alternatives that were
considered, and why each alternative was rejected or deferred.

---

## Index

| ID | Decision | Status |
| --- | --- | --- |
| AD-001 | Extend the existing pipeline in place; do not rewrite | Accepted for planning |
| AD-002 | Event schema 2 is additive with a `capture_meta` version marker | Accepted for planning |
| AD-003 | Capture geometry by default; semantics are opt-in, truncated and masked | Accepted for planning |
| AD-004 | Camera segments are the single source of truth, with a Python numeric mirror | Accepted for planning |
| AD-005 | Motion kinds are pure generator functions in a lookup table | Accepted for planning |
| AD-006 | Outcome selection is explicit-first, changed-only, one per step, budgeted | Accepted for planning |
| AD-007 | Pacing never shortens a scene below its reading need by default | Accepted for planning |
| AD-008 | Beats are derived, not authored | Accepted for planning |
| AD-009 | Application independence means a configurable context selector plus a second sample | Accepted for planning |
| AD-010 | Diagnostics stay advisory in DF-06 | Accepted for planning |
| AD-011 | Extract camera mathematics at M3; keep diagnostics in `render.py` initially | Accepted for planning |
| AD-012 | Camera correctness is proven with a Python mirror, golden strings and one FFmpeg-guarded test | Accepted for planning |

---

## AD-001 - Extend the existing pipeline in place

**Context.** The audit describes a compact, working pipeline whose weakest layer is visual
intelligence, not its foundation. The capture, event log, config, scene generation, camera math,
FFmpeg composition and diagnostics all exist and pass 33 tests.

**Decision.** DF-06 evolves the existing modules. No layer is replaced. The FFmpeg filter chain
stays `fps, zoompan, pad, ass, fades, concat`.

**Alternatives considered.**
- *Rewrite around a timeline/IR model.* Better long-term expressiveness, but it would invalidate
  the current output, tests and documented behaviour, and it is not needed for the six
  workstreams.
- *A separate "visual intelligence" engine consuming the event log.* Cleaner separation, but it
  duplicates scene and camera logic that already works, and the event log is the natural input.
- *Keep everything in `render.py`.* Simplest, but already the main structural debt.

**Consequences.** Every change must be default-preserving and covered by golden tests. The
monolith is addressed incrementally (AD-011), not by a rewrite.

---

## AD-002 - Additive event schema 2 with a version marker

**Context.** `Event` is `{kind, time, step, data: dict}` with no schema version. External
consumers and coding agents read the JSONL. DF-06 adds post-action geometry, assertion targets
and semantic descriptors.

**Decision.** Keep the envelope unchanged. Emit `capture_meta` as the first post-alignment event
with `schema: 2`, tool version, viewport and context selector. Extend existing events with new
`data` keys and add one new `outcome_captured` event. Never rename or remove a field. Consumers
treat a missing `capture_meta` as schema 1.

**Alternatives considered.**
- *Add a `schema` field to every `Event`.* Changes every line and the dataclass, for no extra
  information.
- *A separate sidecar file.* Splits related data across files and complicates replay.
- *A breaking v2 log with renamed fields.* Violates the backward-compatibility requirement.
- *New event kinds for everything (assertion target as its own event).* More events, more joins,
  no benefit; `assertion_passed` is the natural place for its target.

**Consequences.** Old logs still render. New consumers must use `.get` and tolerate unknown keys.
The descriptor dictionaries are the schema; there is one schema, in JSONL.

---

## AD-003 - Geometry by default; semantics opt-in, truncated and masked

**Context.** Outcome framing needs geometry and some semantics (role, label, text, value). The
event log persists on disk and may contain application content. The audit explicitly warns about
sensitive data.

**Decision.** Always capture geometry, visibility and match count for workflow-referenced
selectors. Capture semantics only when `capture.semantics` is `labels` or `text`, truncated to
`capture.max_text`. Capture values only for form controls, and never for `type=password`. Never
capture HTML, full DOM, cookies, storage or network data. Referenced selectors only.

**Alternatives considered.**
- *Full DOM or accessibility snapshot per step.* Powerful but large and sensitive; the standalone
  `explore` command already offers an accessibility snapshot for development.
- *Screenshot per assertion target.* Sensitive, heavy, and the failure screenshot already exists.
- *Always capture text.* Simplest for framing but violates the privacy requirement.
- *Hash text instead of capturing it.* Preserves change detection but blocks readable captions
  and diagnostics; truncation already bounds exposure.

**Consequences.** Relay enables semantics explicitly. Outcome selection can use labels without
text. Privacy tests are part of the browser suite.

---

## AD-004 - Camera segments as the single source of truth

**Context.** The current camera is three point lists (`zoom`, `x`, `y`) with one hardcoded cosine
ease. Intra-scene motion, per-segment easing and numeric testing all need a richer model, but the
FFmpeg consumer needs exactly the three expressions it already takes.

**Decision.** Introduce `CameraState` and `CameraSegment` dataclasses. `camera_segments()` builds
the plan; `camera_keyframes()` becomes a projection to the existing point lists; expressions are
generated from segments with per-segment easing. A Python mirror `sample_segments()` evaluates the
same plan for tests and diagnostics.

**Alternatives considered.**
- *Keep point lists and attach an easing name to each point pair.* Works, but the three axes must
  stay aligned and the pairing is implicit; segments carry begin/end state together.
- *Generate FFmpeg expression strings directly in each motion function.* Untestable numerically
  and duplicated across axes.
- *Adopt an external timeline/keyframe library.* Adds a dependency and is unnecessary.
- *Render each motion as a separate FFmpeg pass.* More encodes, quality loss, slower.

**Consequences.** The default `hold` projection must reproduce the current points. Any deviation is
a reviewed golden change, not an implementation detail. Segment count is capped for expression
size.

---

## AD-005 - Motion kinds as pure generator functions

**Context.** Six motion kinds plus an `auto` policy are required, and more may be added later. A
class hierarchy would be the reflex, but each kind is a small pure transformation of a context
(scene, frames, target, outcome) into segments.

**Decision.** `MOTIONS: dict[str, Callable[[MotionContext], list[CameraSegment]]]`. Adding a kind
is adding a function and a config literal. `auto` is a policy function that picks a kind, not a
motion itself.

**Alternatives** considered. *Subclasses of an abstract `Motion`.* More ceremony for stateless
functions and harder to test in isolation. *A YAML motion DSL with keyframe lists.* Powerful but
premature; no requirement asks for arbitrary authoring. *Hardcoded if/elif in the planner.* Works
but does not scale and hides the kinds.

**Consequences.** No inheritance, no registry framework, no plugin discovery. The table is
internal.

---

## AD-006 - Outcome selection: explicit-first, changed-only, one per step, budgeted

**Context.** Post-action data could point at many changed elements. Framing all of them would be
noisy and unpredictable. The audit explicitly warns against focusing on every changed element.

**Decision.**
1. An explicit `outcome.selector` wins.
2. `outcome.enabled: false` disables.
3. Automatic selection only from assertion targets (not every observed element), visible,
   non-zero, at most 50% of the viewport, changed between before and after.
4. Score: live region/newly visible = 3, text/value changed = 2, geometry only = 1, unchanged =
   rejected.
5. One outcome per step, at most `outcome_budget` automatic outcomes per run, applied
   chronologically; explicit overrides do not consume the budget.
6. Skip the reframe if the target is already contained and the zoom would not change by more
   than 2%.

**Alternatives considered.**
- *Frame every changed assertion target.* Predictable but visually noisy.
- *Generic DOM diff of the whole page.* Expensive, sensitive, and violates "avoid focusing on
  every changed element".
- *Only explicit selectors.* Predictable but does not deliver automatic outcome awareness.
- *Model-based saliency.* Requires an LLM/vision dependency, explicitly out of scope.
- *No budget, but one per chapter.* Chapters repeat in Relay; the budget is simpler and global.
- *Prefer the largest changed area.* Larger is usually the page or a panel, not the metric.

**Consequences.** Relay gets a handful of meaningful reframes. The decision is recorded in the
report with reasons, so authors can tune selectors.

---

## AD-007 - Pacing never shortens below reading need by default

**Context.** The Relay pauses dominate the capture, but several are barely above the reading need
and two are below it. Automatically trimming pauses would harm comprehension.

**Decision.** Keep numeric pauses as authored. The renderer never cuts a scene; it holds captions,
fills excess with optional motion, and reports the excess. `pause: "auto"` is an opt-in
capture-time policy with a reading-need floor, a 0.5 s settle, and an 8 s cap.

**Alternatives considered.**
- *Automatically shorten pauses at render time.* Impossible without cutting footage or speeding
  it up; would harm comprehension.
- *Speed up the video during static tails.* Changes voice/caption timing and looks unnatural.
- *Always use auto pause.* Changes existing workflow semantics without consent.
- *Only warn.* Current behaviour; the audit shows warnings alone do not fix the gap.

**Consequences.** The default output is unchanged. Authors opt into auto pause or motion fill.
Diagnostics quantify the remaining excess.

---

## AD-008 - Beats are derived, not authored

**Context.** The workflow could gain a beat DSL (`beat: outcome`), but the required narrative
concepts can be inferred from assertions, outcomes, chapters and position.

**Decision.** Derive `Beat(kind, scene_index, chapter)` with kinds `establish`, `action`,
`outcome`, `summary`. Use it for diagnostics and for `motion: auto` / `outcome_framing: auto`
policy. Explicit per-step motion and outcome always override. No new YAML beat syntax.

**Alternatives considered.**
- *Author beats in YAML.* More control but more authoring burden and another schema to maintain.
- *No beat model, only metrics.* Loses the narrative grouping the phase explicitly requests.
- *Chapter-based beats only.* Chapters repeat and do not capture interaction outcomes.

**Consequences.** Beats are a heuristic, documented and visible in the report. The Relay workflow does not need editing for beats.

---

## AD-009 - Application independence: context selector plus a second sample

**Context.** The engine has no sample imports, but modal framing and overlay stacking assume a
native `<dialog>`. The phase asks for the minimum abstractions for a second application and
forbids plugin discovery, MCP and a general-purpose agent.

**Decision.** Add `Project.context_selector` (default `dialog:modal`), thread it through
`framing()` and the overlay, and validate with a second local sample app that uses a non-dialog
modal and a custom tab widget. Everything else stays YAML-driven.

**Alternatives considered.**
- *A plugin/entry-point system.* Explicitly out of scope.
- *Per-app adapter classes.* Violates the minimum-abstraction requirement; no second behaviour is
  needed beyond the context selector.
- *Chromium-only, native-dialog-only statement.* Honest but does not advance independence.
- *Add iframe/shadow-DOM support now.* Large, separate problem; out of scope.

**Consequences.** The second app documents what still breaks (iframes, deep shadow DOM,
multi-page, non-Chromium). No new extension framework.

---

## AD-010 - Diagnostics stay advisory in DF-06

**Context.** The audit proposes optional strict mode that fails a render on caption overflow,
out-of-crop targets or excessive static time. Visual metrics are new and need calibration.

**Decision.** DF-06 keeps diagnostics advisory. It adds the metrics, warnings and a baseline, but
no CLI failure gate. Strict mode is deferred.

**Alternatives considered.**
- *Add `--strict` now.* Risks false failures from estimated overlay timings and FFmpeg rounding
  before the metrics are calibrated.
- *Fail on any warning.* The current DF-06 Relay run has zero warnings, but other apps will not.
- *Never gate.* Leaves regressions unnoticed; the E2E and contract tests cover the deterministic
  parts.

**Consequences.** The report is the gate for review, not the exit code. A later phase can add
strict mode once thresholds are validated on two applications.

---

## AD-011 - Extract camera mathematics at M3; keep diagnostics in `render.py` initially

**Context.** `render.py` is 585 lines and mixes concerns. DF-06 adds camera segments, metrics and
policy. Splitting everything at once is risky; splitting nothing makes the file worse.

**Decision.** At M3, move framing, zoom, segment and easing functions into `vouchreel/camera.py`
with re-exports from `render.py` (tests and external imports keep working). Keep diagnostics in
`render.py` until its added logic exceeds roughly 150 lines, then extract
`vouchreel/diagnostics.py` mechanically.

**Alternatives considered.**
- *Split render.py fully at M0.* Large mechanical diff before any behaviour is locked; high merge
  risk.
- *Never split.* Contradicts the audit's highest structural risk.
- *Create both modules immediately.* Diagnostics is simpler and can wait; camera is needed for
  numeric tests first.

**Consequences.** One reviewed extraction at M3 with no behaviour change, proven by goldens. The
package layout stays flat.

---

## AD-012 - Prove camera correctness with a mirror, goldens and one FFmpeg test

**Context.** FFmpeg expressions are strings evaluated by FFmpeg; a typo can render a plausible but
wrong crop. Existing tests only check substrings.

**Decision.** Three layers:
1. A Python mirror of the segment evaluator tested against hand-computed easing values,
   continuity, monotonicity and containment at 100 samples per segment.
2. Golden expression strings for a fixed fixture, plus structural assertions (segment boundaries,
   constants, no sub-frame segments).
3. One FFmpeg-guarded integration test that renders a tiny synthetic capture and validates the
   output.

**Alternatives considered.**
- *Only golden strings.* Catches changes, not wrongness.
- *Only the mirror.* Does not prove the emitted expression matches the mirror.
- *A full FFmpeg expression parser/interpreter in Python.* Overkill and a new maintenance burden.
- *Frame-by-frame visual comparison.* Slow, brittle, and no reference frames.

**Consequences.** Logic bugs are caught without FFmpeg; expression bugs are caught by goldens and
the guarded E2E. The mirror and generator share segment data, so divergence is limited to
formatting, which goldens cover.

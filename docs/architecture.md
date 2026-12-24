# Architecture

Vouchreel has four independent layers.

1. **Configuration**. Pydantic models validate the declarative project and workflow loaded from YAML. Relative project URLs and branding files resolve against the configuration file. Visual options cover the cursor, click ripple, highlight, camera margin and minimum framing, zoom easing and the maximum caption lines.
2. **Browser execution**. Playwright owns browser/context lifetimes, navigation, actions, assertions and accessibility inspection. Structured events record successful and failed execution, action timestamps, the coordinates of targeted elements and, when the configured context layer is open, the union of the target and context bounds. The event clock is aligned with the first painted page, because the recorder timeline starts there. Capturing uses Playwright's continuous browser video recording. Schema-2 instrumentation adds a `capture_meta` marker and privacy-bounded element descriptors around each step (see *Capture instrumentation and privacy*).
3. **Visual effects**. The default DOM effects provider installs a shadow DOM overlay with a pointer, animated movement, temporary element highlights and click ripples. It does not replace application content. The overlay is pointer-transparent and follows the configured context layer when it is a native dialog. The renderer frames the target (or context) with a minimum size and margin, clamps zoom so the framed area stays in view, and eases zoom and focal-point keyframes. It draws chapter headings and explanatory captions with adaptive sizes in a reserved bottom band.
4. **Composition**. Pillow draws branded title and closing cards and measures them for overflow. FFmpeg decodes the recorded WebM, applies the camera, captions and fades, and encodes 1920×1080 H.264 at 30 FPS. The browser body is scaled 1:1 or down into a 900-pixel-high area above a 168-pixel caption band. A concatenation step joins the opening, body and closing. The output is decoded and checked for format.

```mermaid
flowchart LR
    YAML[Project YAML] --> Config[Validated project]
    Config --> Browser[Playwright executor]
    Browser --> Events[JSONL events]
    Browser --> Footage[Raw browser video]
    Browser --> Frames[Keyframes]
    Events --> Renderer[FFmpeg composition]
    Footage --> Renderer
    Config --> Renderer
    Renderer --> MP4[MP4 and SRT]
    Renderer --> Visual[Visual diagnostics]
    MP4 --> Validate[Decode validation]
```

## Extension interfaces

`CaptureProvider` returns a `CaptureResult` that provides a footage path, structured events and elapsed duration. `Renderer` accepts this capture and validated project. `BrowserEffects` defines installation, movement, highlighting and click feedback. Replace implementations through dependency injection or direct Python orchestration. The core has no sample application imports.

Coding agents and future MCP adapters can consume the exploration JSON and execution JSONL through stable field names. Workflows can be authored from text-only inspection and explicit selectors. The initial CLI is a thin adapter around the Python API.

## Capture instrumentation and privacy

The JSONL envelope is unchanged: `{"kind", "time", "step", "data"}`. Schema 2 is additive. After the event clock is aligned, `capture_meta` records `schema: 2`, the tool and version, the viewport and the configured `context_selector`. Consumers treat a missing `capture_meta` as schema 1. No existing event or field is renamed or removed.

A descriptor is a plain dictionary with exactly these keys:

```json
{
  "selector": "#total", "count": 1, "present": true, "visible": true,
  "box": {"x": 1180.0, "y": 132.0, "width": 24.0, "height": 22.0},
  "tag": "b", "role": null, "label": "Total deliverables", "text": "6", "value": null
}
```

- `box` uses Playwright bounding-box coordinates in viewport CSS pixels, rounded to two decimals. It is `null` when the element is absent or invisible.
- `count` is the number of matches; geometry and semantics come from the first match.
- `tag`, `role`, `label`, `text` and `value` are `null` unless `capture.semantics` enables them. `labels` captures tag, role, label and non-secret form values; `text` additionally captures visible text. Semantics are `none` by default.
- `text` and `label` are whitespace-collapsed and truncated to `capture.max_text` (default 120, maximum 1000).
- `value` is captured only for `input`, `select` and `textarea` whose field is not classified as sensitive. Hidden elements expose no label, text or value, and sensitive elements expose no text either. Text of unrelated page content is never read: only selectors referenced by the workflow (target, assertions, `observe`, context) are inspected.

Sensitive-field classification is a conservative heuristic over the input type, `name`, `id`, `autocomplete`, accessible label and placeholder. It treats the following as sensitive: password/credential fields; email and telephone input types; password, one-time-code and payment autocomplete hints; and words or word pairs such as token, api key, access token, secret, session id, otp, one-time/verification/security code, card number, cvv, ssn, iban, phone number and email address. It is deliberately not based on autocomplete alone. Ordinary application fields (title, search, owner, notes, author) keep their values. The classifier is defensive, not a guarantee: it can have false positives (an ordinary field named `token-count`) and false negatives (a secret held in a field with innocuous naming, or a secret embedded in a wrapper's visible prose).

URLs written to the event log are sanitized consistently: `navigation`, `step_passed`, the before/after URLs in `outcome_captured`, URL-kind assertion expectations in both `assertion_passed` and `outcome_captured`, and URL tokens inside failure error text. Query strings and fragments are replaced with `<redacted>`, user-info credentials are removed, and scheme, host and path are preserved. Relative, `file://` and malformed URLs are handled; opaque payload schemes (`data:`, `javascript:`, `mailto:`, `tel:`, `sms:`) keep only their scheme. Path segments are still shown because they are useful, and they can themselves contain sensitive identifiers (user IDs, emails, object names); a URL with no query is not automatically safe.

Instrumentation points: a pre-action snapshot of the target, assertion selectors, `observe` selectors, context and URL; an `assertion_passed` target descriptor immediately after each assertion is evaluated; and a post-assertion snapshot emitted as `outcome_captured` with before/after descriptors for the same selectors plus URL state. Descriptor gathering is time-bounded (500 ms per operation) and best effort: detached elements, invalid selectors and timeouts degrade to an absent descriptor instead of failing the step.

Privacy limits are deliberate and documented honestly: no page HTML, DOM tree, cookies, storage or network data is collected; truncation bounds exposure but is not anonymisation, and a truncated secret is still a leak; URL sanitization removes query, fragment and credentials but not sensitive path content; free-form browser error text is best-effort URL-scrubbed, not otherwise rewritten; captions, selectors and application labels are authored or application content; and enabling `text` or `labels` on a page with sensitive material that the heuristic does not recognise remains the author's responsibility. The event log is written to disk by design.

## Outcome domain

`vouchreel/outcomes.py` is the browser-independent outcome domain. It works on JSON-native dictionaries produced by the capture layer and defines closed vocabularies: outcome statuses `verified`, `failed`, `inconclusive`, `observed`; assertion statuses `passed`, `failed`, `error`, `not_evaluated`; and two reason vocabularies. Outcome reasons are `no_assertions`, `all_assertions_passed`, `assertion_failed`, `assertion_error`, `target_missing`, `page_unavailable`, `capture_aborted`. Assertion reasons are `expectation_met`, `expectation_not_met`, `invalid_selector`, `page_unavailable`, `target_detached`, `descriptor_unavailable`, `capture_aborted`. The two stay distinct except for `page_unavailable` and `capture_aborted`, which apply at both levels. Assertion IDs are deterministic and unique within a capture: `step-{step}-a{position}`.

Outcome derivation follows this truth table:

| Condition | Outcome |
|---|---|
| No assertions, step completed | `observed` |
| All evaluated assertions passed | `verified` |
| At least one assertion failed | `failed` |
| No definitive failure, at least one evaluation error | `inconclusive` |
| Capture aborted before evaluation | `inconclusive` |

A definitive failure takes precedence over evaluation errors, and an abort is only decisive when nothing failed. Assertions that were not evaluated can never produce `verified`. An assertion timeout is classified as `failed` by the browser integration when it is evaluated.

A conclusion records the step, status, reason, assertion summaries, `verified_claims` (only passed assertions, referenced by ID), `unverified_changes`, `contradictions`, `warnings` and `stability`. `changed_fields(before, after)` compares two descriptors field by field in canonical order and reports only changes: a change never implies success or failure. A descriptor change is unverified unless a passed assertion with the same selector can vouch for that field. Stability is `stable`, `unstable` or `unknown`; one-sided observations stay unknown rather than being inferred.

Replay is plain serialization: `read_events(path)` reconstructs `Event` objects from a UTF-8 JSONL log with ordering and payloads preserved, raising a clear error for malformed records, and `outcomes_from(events)` extracts `outcome_concluded` payloads in order, ignoring unrelated and unknown kinds so historical logs without conclusions replay as an empty list.

Privacy stays layered: the capture layer owns sanitization of URLs, descriptors and assertion expectations. The outcome domain never reads page content, carries no expectation of its own, and never persists raw exception text; it only references already-sanitized assertion records by ID.

## Camera model

Each scene contributes a camera shot. A shot's focal frame is the target box, unioned with the configured application context (default `dialog:modal`), expanded to a minimum fraction of the viewport, padded by a configurable margin and shifted inside the viewport. The effective zoom is the smallest of the authored zoom, the zoom at which that frame exactly fills the view, and the authored limit. Zoom and focal point become time-keyframed segments interpolated with a cosine ease. A flat segment holds the current zoom between adjacent scenes, so back-to-back shots do not dip to full frame. After the last scene the zoom eases back to 1 while the body fades out.

## Caption model

Captions are rendered in ASS with bottom alignment inside the reserved band. Each caption is wrapped explicitly and the largest font size that fits the configured line count and band height is selected. Chapter text is placed above the caption using the measured caption block height, so wrapping cannot push text off screen. The SRT mirrors the same scenes with the opening-card offset. Long captions that do not fit at the minimum size are still rendered but reported.

## Timing and failure semantics

The event clock begins when the browser context is created and is re-based immediately after the first navigation, matching the recorder's first painted frame. Story intervals cover pointer movement, interaction, assertions and reading pause. Short gaps between scenes are covered by holding the previous caption and camera shot. The body ends after the final reading pause plus the fade, so recorder padding is never shown. Video recording is finalized when the context closes. Errors emit a `step_failed` event with the step and error and attempt a diagnostic screenshot. Failed execution does not proceed into video composition.

## Diagnostics

`visual-report.json` records the body composition, caption band, per-scene camera frame and crop, whether the target and frame are visible, caption size and line count, card text sizes, idle seconds, caption-hold seconds and reading-pace warnings. The CLI copies the summary, warnings and notes into `report.json`. Diagnostics are advisory and do not fail a render.

Current scope includes a single browser page, top-level document interactions, and silent videos. Browser-native scroll, selectors and assertions are supported. See PLAN.md for remaining enhancements.

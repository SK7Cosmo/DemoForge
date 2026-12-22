# Architecture

DemoForge has four independent layers.

1. **Configuration**. Pydantic models validate the declarative project and workflow loaded from YAML. Relative project URLs and branding files resolve against the configuration file. Visual options cover the cursor, click ripple, highlight, camera margin and minimum framing, zoom easing and the maximum caption lines.
2. **Browser execution**. Playwright owns browser/context lifetimes, navigation, actions, assertions and accessibility inspection. Structured events record successful and failed execution, action timestamps, the coordinates of targeted elements and, when a native modal is open, the union of the target and dialog bounds. The event clock is aligned with the first painted page, because the recorder timeline starts there. Capturing uses Playwright's continuous browser video recording.
3. **Visual effects**. The default DOM effects provider installs a shadow DOM overlay with a pointer, animated movement, temporary element highlights and click ripples. It does not replace application content. The overlay is pointer-transparent and follows an open modal dialog. The renderer frames the target (or dialog context) with a minimum size and margin, clamps zoom so the framed area stays in view, and eases zoom and focal-point keyframes. It draws chapter headings and explanatory captions with adaptive sizes in a reserved bottom band.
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

## Camera model

Each scene contributes a camera shot. A shot's focal frame is the target box, unioned with an open `dialog:modal`, expanded to a minimum fraction of the viewport, padded by a configurable margin and shifted inside the viewport. The effective zoom is the smallest of the authored zoom, the zoom at which that frame exactly fills the view, and the authored limit. Zoom and focal point become time-keyframed segments interpolated with a cosine ease. A flat segment holds the current zoom between adjacent scenes, so back-to-back shots do not dip to full frame. After the last scene the zoom eases back to 1 while the body fades out.

## Caption model

Captions are rendered in ASS with bottom alignment inside the reserved band. Each caption is wrapped explicitly and the largest font size that fits the configured line count and band height is selected. Chapter text is placed above the caption using the measured caption block height, so wrapping cannot push text off screen. The SRT mirrors the same scenes with the opening-card offset. Long captions that do not fit at the minimum size are still rendered but reported.

## Timing and failure semantics

The event clock begins when the browser context is created and is re-based immediately after the first navigation, matching the recorder's first painted frame. Story intervals cover pointer movement, interaction, assertions and reading pause. Short gaps between scenes are covered by holding the previous caption and camera shot. The body ends after the final reading pause plus the fade, so recorder padding is never shown. Video recording is finalized when the context closes. Errors emit a `step_failed` event with the step and error and attempt a diagnostic screenshot. Failed execution does not proceed into video composition.

## Diagnostics

`visual-report.json` records the body composition, caption band, per-scene camera frame and crop, whether the target and frame are visible, caption size and line count, card text sizes, idle seconds, caption-hold seconds and reading-pace warnings. The CLI copies the summary, warnings and notes into `report.json`. Diagnostics are advisory and do not fail a render.

Current scope includes a single browser page, top-level document interactions, and silent videos. Browser-native scroll, selectors and assertions are supported. See PLAN.md for remaining enhancements.

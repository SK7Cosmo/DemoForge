# Architecture

DemoForge has four independent layers.

1. **Configuration**. Pydantic models validate the declarative project and workflow loaded from YAML. Relative project URLs and branding files resolve against the configuration file.
2. **Browser execution**. Playwright owns browser/context lifetimes, navigation, actions, assertions and accessibility inspection. Structured events record successful and failed execution and the coordinates of targeted elements. Capturing uses Playwright's continuous browser video recording.
3. **Visual effects**. The default DOM effects provider installs a shadow DOM overlay with a pointer, animated movement, temporary element highlights and click ripples. It does not replace application content. The overlay is pointer-transparent. The renderer uses the recorded target box and time intervals for eased zoom and pan, chapter headings and explanatory captions.
4. **Composition**. Pillow draws branded title cards. FFmpeg decodes the recorded WebM, applies visual composition and encodes 1920×1080 H.264 at 30 FPS. A concatenation step joins the opening, body and closing. The output is decoded and checked for format.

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
    MP4 --> Validate[Decode validation]
```

## Extension interfaces

`CaptureProvider` returns a `CaptureResult` that provides a footage path, structured events and elapsed duration. `Renderer` accepts this capture and validated project. `BrowserEffects` defines installation, movement, highlighting and click feedback. Replace implementations through dependency injection or direct Python orchestration. The core has no sample application imports.

Coding agents and future MCP adapters can consume the exploration JSON and execution JSONL through stable field names. Workflows can be authored from text-only inspection and explicit selectors. The initial CLI is a thin adapter around the Python API.

## Timing and failure semantics

The event clock begins when the page is created. Story intervals cover pointer movement, interaction, assertions and reading pause. The browser recording and event clock are started near each other, so synchronization has a small possible startup offset. Video recording is finalized when the context closes. Errors emit a `step_failed` event with the step and error and attempt a diagnostic screenshot. Failed execution does not proceed into video composition.

Current scope includes a single browser page, top-level document interactions, and silent videos. Browser-native scroll, selectors and assertions are supported. See PLAN.md for remaining enhancements.

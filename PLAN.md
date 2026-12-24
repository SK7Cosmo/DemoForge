# Vouchreel implementation plan

## Completed

- DF-01: Installable package, all five Typer commands, strict YAML validation, structured execution events and provider interfaces.
- DF-02: Chromium session, DOM/accessibility exploration, interactive target bounds, navigation, click, type, scroll, hover, wait, select and assertions.
- DF-03: Animated cursor and ripple, target highlighting, eased zoom and pan, benefit-led captions, chapter headings, reading pauses and branded bookends.
- DF-04: Continuous Playwright browser video recording, FFmpeg H.264 composition, 1080p/30 FPS, SRT captions, keyframe screenshots and decode validation.
- DF-05: Relay sample workspace and reusable YAML workflow. The first 70.97-second render passed 10 steps and 8 assertions and decoded successfully. It was opened in Windows Media Player and inspected using extracted video frames.
- Editable package installation succeeded. All 13 automated tests passed, including live exploration and a failed assertion with recorded diagnostics.
- Final revised render adds status update, improves dashboard framing and removes recorder tail padding. The 75.53-second video passed 11 workflow steps, 10 assertions and a full decode check.
- Final video opened in Windows Media Player and sampled frames inspected. See [execution and validation report](docs/validation.md).
- DF-06: Independent baseline validation and presentation refinement on `feat/df-06-presentation-refinement`.
  - Event clock is re-based at the first painted page; measured event/footage offset dropped from about 0.19 s to about 0.07 s.
  - Camera frames union the target with an open modal dialog, enforce a minimum context size, pad the frame and clamp the zoom to what keeps that frame visible.
  - Zoom and focal point are keyframed with cosine easing that holds through adjacent scenes instead of dipping back to 1.
  - Captions are bottom-anchored, adaptively sized, explicitly wrapped and diagnosed for overflow; chapter and caption are stacked from measured line heights.
  - Captions are held across inter-scene gaps (1.23 s of previously blank time in the Relay run) and the body fades out after the final reading pause.
  - `visual-report.json` records camera crops, caption fit, card fit, idle time and reading-pace warnings.
  - Revised Relay walkthrough: 77.20 s, 1920×1080 at 30 FPS, 11 steps, 10 assertions, full decode, zero visual warnings. 33 automated tests pass.

## Pending extensions

- Optional narration and audio composition, automatic story drafting, dynamic plugin discovery, multi-page and cross-origin frame automation, and broader browser compatibility.
- Semantic (model-based) visual review. Current validation is geometric and frame-sampled.

## Known limitations

- Silent, single-page desktop Chromium walkthroughs. Multi-tab stories and narration are future extensions.
- A residual synchronization offset of roughly one to three frames remains because the recorder's first frame timestamp is not exposed by Playwright.
- Caption metrics are estimated with Pillow using the configured font (Arial fallback); an exotic font may wrap differently in libass.
- Visual diagnostics are advisory. They are written to the report and shown by the CLI but do not fail a render.
- Workflows are authored via YAML. Automatic story generation, recorder-driven workflow authoring and plugin discovery are pending.
- Initial visual effects target top-level documents and native modal dialogs. Cross-origin frame overlays are pending.
- Visual review is performed on extracted frames. No automated semantic check exists for arbitrary layouts.

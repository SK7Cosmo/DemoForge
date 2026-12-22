# Execution and validation report

## DF-06 presentation refinement

Branch `feat/df-06-presentation-refinement`, based on `main` at `4ac2c21` (tag `v0.1.0`).

### Independent baseline validation

The repository was clean on `main` with the DF-01–05 baseline and the `v0.1.0` tag. The baseline artifacts were copied to `output/baseline-v0.1.0/` before any new render, and `output/final/` was left untouched.

Executed against the unmodified baseline:

- `python -m pytest -q`: 13 passed in 18.56 s.
- `demoforge doctor --project examples/workflow.yaml`: Chromium 159.0.8154.108 launched; FFmpeg 9.0.2 reported.
- `demoforge validate examples/workflow.yaml`: valid, 11 workflow steps.
- `demoforge explore examples/workflow.yaml --output output/exploration-df06.json`: 16 interactive elements discovered.
- `demoforge render examples/workflow.yaml --output output/df06-baseline-repro`: 75.73 s (the report documents 75.53 s), 1920×1080, 30 FPS, 11 steps, 10 assertions, full decode passed, 2,326,839 bytes.

Reproducible baseline defects, each observed rather than assumed:

1. **Event clock lagged the footage.** In the raw recording the task dialog appeared at 12.84 s while the corresponding event was logged at 13.03 s, and saving appeared at 24.88 s versus 25.06 s. The measured offset was about 0.19 s, because the event clock started after the recorder timeline.
2. **Captions could be clipped.** ASS captions used top alignment with `MarginV` 993/963. Any caption that wrapped to two lines grew downward past the bottom of the 1080-pixel frame. A regression test now demonstrates the overflow case.
3. **Camera ignored target size and dialog context.** Zoom was derived only from the target centre. A wide target could be cropped, and a field inside a modal was framed as a tiny box rather than the dialog.
4. **No visual diagnostics.** `report.json` checked resolution, FPS and decode only. Text overflow, out-of-bounds framing and reading pace were not reported.
5. **Reading pace was unchecked.** Step 8 displayed 12 words for 3.77 s.
6. **Composition wasted space.** The 1600×900 recording was upscaled to 1678×944 and only 126 pixels were reserved under it for captions.

### Changes implemented

- Camera: modal-dialog union, minimum context frame, viewport margin, frame shifting inside the viewport, zoom clamped to the framed area, keyframed zoom and focal point with cosine easing and held zoom between adjacent shots.
- Captions: bottom-anchored stacking, explicit wrapping, adaptive font size, measured chapter offset, per-caption overflow diagnostics.
- Timing: event clock re-based after the first navigation, captions held across inter-scene gaps, body fade-out after the final reading pause instead of over it, body trimmed to the story rather than recorder padding.
- Example: the modal zoom was raised to 1.40 (clamped to 1.31 by the camera) and step 8's pause increased from 3 s to 4 s to satisfy the reading-pace diagnostic.
- Validation: `visual-report.json` with camera crops, caption fit, card fit, idle and held seconds, warnings and notes; the CLI copies the summary into `report.json`.
- Cards: title and subtitle shrink to fit the safe area; overflow is reported.

### Revised deliverable

- Video: `output/df06-final/walkthrough.mp4`
- Subtitles: `output/df06-final/walkthrough.srt`
- Structured events: `output/df06-final/events.jsonl`
- Validation report: `output/df06-final/report.json` and `output/df06-final/visual-report.json`
- Contact sheet: `output/df06-final/review/contact-sheet.jpg`
- Baseline contact sheet: `output/baseline-v0.1.0/review/contact-sheet-df06.jpg`

| Check | Observed result |
| --- | --- |
| Video duration | 77.20 s |
| Video format | MP4 / H.264 High, yuv420p |
| Output geometry | 1920 × 1080 |
| Frame rate | 30 FPS |
| Independent full FFmpeg decode | Passed (exit code 0, no errors) |
| Workflow actions | 11 passed |
| Assertions | 10 passed |
| Browser keyframe screenshots | 7 |
| Final file size | 2,345,252 bytes |
| Automated tests | 33 passed in 23.29 s |
| Visual warnings | 0 |
| Camera-limited scenes | 1 (requested 1.40, effective 1.31) |
| Caption overflow | 0 |

### Measured improvements

- **Synchronization.** The dialog marker moved from an event offset of about 0.19 s to 0.075 s, and the save marker from 0.18 s to 0.061 s, measured by detecting visual change points in the raw recording and comparing them with `action_performed` events. A controlled probe (colour-change marker) confirmed the residual is about 0.15 s with the aligned clock versus 0.67 s with the old origin.
- **Composition.** The body is now 1600×900 at the default viewport, exactly 1:1 instead of a 1.049× upscale, and the caption band grew from 126 to 168 pixels.
- **Caption continuity.** 1.233 s of inter-scene blank time is now covered by held captions; the SRT is contiguous where scenes touch.
- **Readability.** Step 8 now has 4.77 s for 12 words (previously 3.77 s), clearing the reading-pace warning. Long captions shrink before they wrap past the configured two lines.
- **Camera framing.** Step 4 frames the 684×685 dialog context rather than the 476×51 input, and the requested 1.40 zoom is clamped to 1.31 so the frame is never cropped.

### Before/after comparison

The two contact sheets sample the same caption midpoints from the baseline and the revised video. The opening and closing cards are essentially unchanged. The differences are:

- The browser body sits higher with a clearly separated caption band, and the dashboard is no longer upscaled.
- Captions are bottom-anchored with a visible gap under the body; the chapter line sits directly above its caption.
- During the task dialog, the revised camera centres the full dialog instead of the input field and keeps it inside the frame.
- Captions no longer blink off between steps.

Frames were extracted and inspected as images. The final file was decoded in full; it was not opened in a media player in this environment.

### Commands executed

- `git status`, `git branch -a`, `git remote -v`, `git log`, `git tag -l`
- `python -m pytest -q` (baseline and final)
- `demoforge doctor`, `demoforge validate`, `demoforge explore`, `demoforge render`
- Independent `ffmpeg -i` and `ffmpeg -v error -i ... -f null -` checks on the final MP4
- Scene-change detection and frame extraction on the raw WebM recordings for synchronization measurement
- `output/sync_probe.py` and `output/sync_probe2.py` controlled clock probes

### Remaining limitations at DF-06

- A residual offset of roughly one to three frames remains, because Playwright does not expose the recorder's first-frame timestamp.
- Caption metrics are measured with Pillow and the configured font; libass may wrap an exotic font differently.
- Visual diagnostics are advisory and do not fail a render.
- The implementation is still single-page, silent, Chromium-focused and vision-independent. No narration, multi-tab, MCP or automatic storytelling was added.

## v0.1.0 baseline report (preserved)

> This section is the original DF-01–05 report, preserved unchanged for comparison. Its artifacts remain in `output/final/` and were copied to `output/baseline-v0.1.0/`.

### Final deliverable

- Video: [walkthrough.mp4](../output/final/walkthrough.mp4)
- Subtitles: [walkthrough.srt](../output/final/walkthrough.srt)
- [Structured execution log](../output/final/events.jsonl)
- [Machine-readable validation report](../output/final/report.json)
- [Exploration JSON](../output/exploration.json)
- [Extracted-frame review contact sheet](../output/final/review/contact-sheet.jpg)

| Check | Observed result |
| --- | --- |
| Video duration | 75.53 seconds |
| Video format | MP4 / H.264 |
| Output geometry | 1920 × 1080 |
| Frame rate | 30 FPS |
| Full FFmpeg decode | Passed |
| Workflow actions | 11 passed |
| Assertions | 10 passed |
| Browser keyframe screenshots | 7 |
| Final file size | 2,407,937 bytes |
| Automated tests | 13 passed |

The actual browser capture ran for 63.531 seconds, followed by composition with two six-second branded cards. The sample's URL points to a local HTML application. Playwright recorded a continuous WebM in the raw output directory through the real browser recording API. The finished MP4 was generated using DemoForge's reusable capture and renderer providers.

### Commands executed

- `python -m pip install -e ".[ffmpeg,test]"` completed, creating an installed DemoForge 0.1.0 package and CLI.
- `demoforge doctor --project examples/workflow.yaml` (using the equivalent Python module entry point) launched Chromium 159.0.8154.108 and reported FFmpeg 9.0.2.
- `demoforge validate examples/workflow.yaml` passed and reported 11 configured steps on the final workflow.
- `demoforge explore examples/workflow.yaml --output output/exploration.json` discovered 16 interactive DOM elements and exported the accessibility snapshot.
- `demoforge init --path output/starter.yaml` created a starter workflow, which passed validation.
- `python -m demoforge render examples/workflow.yaml --output output/final` exited successfully and produced the final report.
- `python -m pytest -q` reported `13 passed in 55.10s`. Tests include field validation, event logging, subtitle timestamps, zoom expressions, real browser exploration, assertion failure, and capture failure diagnostics.

### Demonstrated product story

Relay is a synthetic, functional project workspace. The walkthrough opens with a problem and value proposition, shows the shared dashboard, creates a deliverable, changes its status and confirms the metric updates, isolates active work, searches for a deliverable, then revisits completed work and closes with the product's benefit. The workflow asserts actual DOM state after interactions.

### Visual review

The first 70.97-second iteration was opened in Windows Media Player Legacy. Actual MP4 frames were extracted and reviewed for headings, captions, pointer placement, focus and framing. The first review identified a prolonged fade near the closing and dashboard edges cropped during filter and search zoom. The renderer now trims the body at the recorded story end. The example uses a reduced zoom while the task dialog is visible, leaving the dashboard fully framed during filter and search.

The final 75.53-second MP4 was opened in Windows Media Player Legacy. The opening and the status-change scene were verified in playback, including the highlighted control, visible pointer, success toast, updated count and separate chapter/caption band. The extracted final frames at 3, 9, 18, 21, 27, 34, 39, 45, 54, 64, 69 and 73 seconds show the intended progression. Text remains in the reserved caption band, important controls and the modal stay visible, cursor feedback appears on target elements, and the closing card follows the final feature. Dashboard navigation can be incidentally clipped during the deliberate modal zoom. The opening and closing use fades through the configured background color. Video playback and sampled frames were visually examined, and the entire file was programmatically decoded.

### Remaining limitations

The initial release targets a single desktop Chromium page and silent authored workflows. Caption text, chapters, reading pauses and target zoom are chosen in YAML. Automatic narrative drafting, narration, multi-tab support, cross-origin frame overlays and dynamic plugin discovery are pending. Recorder and event timestamps are started close together, and a minor synchronization offset can remain. Exceptional text lengths, unconventional screen ratios and non-Chromium browsers have not been visually qualified.

# Execution and validation report

## Final deliverable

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

## Commands executed

- `python -m pip install -e ".[ffmpeg,test]"` completed, creating an installed DemoForge 0.1.0 package and CLI.
- `demoforge doctor --project examples/workflow.yaml` (using the equivalent Python module entry point) launched Chromium 159.0.8154.108 and reported FFmpeg 9.0.2.
- `demoforge validate examples/workflow.yaml` passed and reported 11 configured steps on the final workflow.
- `demoforge explore examples/workflow.yaml --output output/exploration.json` discovered 16 interactive DOM elements and exported the accessibility snapshot.
- `demoforge init --path output/starter.yaml` created a starter workflow, which passed validation.
- `python -m demoforge render examples/workflow.yaml --output output/final` exited successfully and produced the final report.
- `python -m pytest -q` reported `13 passed in 55.10s`. Tests include field validation, event logging, subtitle timestamps, zoom expressions, real browser exploration, assertion failure, and capture failure diagnostics.

## Demonstrated product story

Relay is a synthetic, functional project workspace. The walkthrough opens with a problem and value proposition, shows the shared dashboard, creates a deliverable, changes its status and confirms the metric updates, isolates active work, searches for a deliverable, then revisits completed work and closes with the product's benefit. The workflow asserts actual DOM state after interactions.

## Visual review

The first 70.97-second iteration was opened in Windows Media Player Legacy. Actual MP4 frames were extracted and reviewed for headings, captions, pointer placement, focus and framing. The first review identified a prolonged fade near the closing and dashboard edges cropped during filter and search zoom. The renderer now trims the body at the recorded story end. The example uses a reduced zoom while the task dialog is visible, leaving the dashboard fully framed during filter and search.

The final 75.53-second MP4 was opened in Windows Media Player Legacy. The opening and the status-change scene were verified in playback, including the highlighted control, visible pointer, success toast, updated count and separate chapter/caption band. The extracted final frames at 3, 9, 18, 21, 27, 34, 39, 45, 54, 64, 69 and 73 seconds show the intended progression. Text remains in the reserved caption band, important controls and the modal stay visible, cursor feedback appears on target elements, and the closing card follows the final feature. Dashboard navigation can be incidentally clipped during the deliberate modal zoom. The opening and closing use fades through the configured background color. Video playback and sampled frames were visually examined, and the entire file was programmatically decoded.

## Remaining limitations

The initial release targets a single desktop Chromium page and silent authored workflows. Caption text, chapters, reading pauses and target zoom are chosen in YAML. Automatic narrative drafting, narration, multi-tab support, cross-origin frame overlays and dynamic plugin discovery are pending. Recorder and event timestamps are started close together, and a minor synchronization offset can remain. Exceptional text lengths, unconventional screen ratios and non-Chromium browsers have not been visually qualified.

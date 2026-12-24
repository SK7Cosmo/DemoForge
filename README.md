# Vouchreel

Vouchreel is an evidence-first workflow intelligence platform: it records real Chromium application interactions and turns a declarative walkthrough into a branded, caption-led MP4. All browser automation, storytelling and encoding run locally. No API keys are required.

## Install on Windows

Use Python 3.10 or newer. From the project directory in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[ffmpeg,test]"
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path (Get-Location) '.venv\browsers')
python -m playwright install ffmpeg
vouchreel doctor --project examples/workflow.yaml
```

The example uses locally installed Chrome. For managed Chromium, run `python -m playwright install chromium` with the same environment variable and remove `browser_channel: chrome` from the workflow. A normal FFmpeg installation on PATH is also supported. Use a build containing libx264, libass and zoompan.

If script activation is disabled, run commands through `.\.venv\Scripts\python.exe -m vouchreel` instead. Keep the recording binary path set in the current shell.

## Generate the example

```powershell
vouchreel validate examples/workflow.yaml
vouchreel explore examples/workflow.yaml --output output/exploration.json
vouchreel render examples/workflow.yaml --output output/my-run
```

The sample application is a self-contained local HTML workspace with task creation, status changes, filtering and search. No server is needed. Open the generated `output/my-run/walkthrough.mp4` in a media player.

The verified 77.20-second DF-06 demonstration is [output/df06-final/walkthrough.mp4](output/df06-final/walkthrough.mp4). The v0.1.0 baseline is preserved at [output/baseline-v0.1.0/walkthrough.mp4](output/baseline-v0.1.0/walkthrough.mp4). See the [execution and validation report](docs/validation.md) for the actual run evidence and the before/after comparison.

Each render requires an empty output directory and exports:

- `walkthrough.mp4` — 1920×1080, 30 FPS H.264 video.
- `walkthrough.srt` — timed captions including the opening offset.
- `keyframes/` — requested original browser screenshots.
- `events.jsonl` — timestamped step, action, assertion and descriptor events (schema 2).
- `report.json` — decoded output properties and execution counts.
- `visual-report.json` — camera framing, caption fit, card fit, idle time and pacing diagnostics.
- Raw browser recording, caption styling and encoder diagnostic logs.

## Adapt to another application

`vouchreel init` writes a starter project. Change its URL, browser channel, opening and closing copy, branding, and workflow. A relative URL is resolved against the workflow file as a local HTML file. Run `explore` while developing to discover DOM selectors, labels and bounding boxes as structured JSON with an accessibility snapshot.

```yaml
url: http://localhost:3000
browser_channel: chrome
branding:
  name: My product
  accent: "#68E1BA"
  background: "#142B35"
  foreground: "#FFFFFF"
  font: Arial
opening:
  title: Bring your work together
  subtitle: A clearer view of the work that matters.
  duration: 5
closing:
  title: See the difference
  subtitle: Keep your team aligned.
  duration: 5
workflow:
  - action: click
    selector: '[data-testid="new-task"]'
    chapter: PLAN THE WORK
    caption: Capture deliverables in one shared plan.
    pause: 5
    zoom: 1.15
    keyframe: true
    assertions:
      - kind: visible
        selector: '[role="dialog"]'
```

Actions include `navigate` (optional relative or absolute `url`), `click`, `type` (with `text`), `select` (native select option value in `text`), `scroll` (with `scroll_y` wheel delta), `hover`, and `wait` (with `pause` in seconds). Action selectors use Playwright syntax. The optional `chapter`, `caption`, `pause`, `zoom`, `highlight`, and `keyframe` properties control storytelling. Assertions include visible, hidden, text (contains), value (equals), and URL (equals).

The `visuals` block tunes presentation: `cursor`, `click_indicator`, `highlight`, `cursor_duration`, `transition`, `camera_margin` (context padding as a fraction of the smaller viewport side), `camera_min_ratio` (minimum framed area of the viewport) and `caption_max_lines`. Camera zoom is always clamped so the framed target stays visible, and captions are sized to fit the reserved band.

Semantic instrumentation is opt-in. The `capture` block accepts `semantics` (`none` by default, `labels`, or `text`) and `max_text` (default 120). `context_selector` (default `dialog:modal`) names the element that represents application context for framing, the effects overlay and captured descriptors. Per-step `observe` selectors record extra element descriptors before and after the step.

Privacy protections are defensive, not guarantees. Password values and hidden-element text are never captured. Values of fields classified as sensitive (credentials, tokens, sessions, one-time codes, payment data, email, phone) are dropped, and sensitive elements expose no text. URLs written to the event log have their query string, fragment and embedded credentials redacted, while scheme, host and path are preserved. Truncation does not make a secret safe, path segments can contain sensitive identifiers, and the classifier can miss a secret with innocuous naming. Leave semantics at `none` unless the demonstrated page contains no sensitive content.

Use feature benefit copy for captions. Allow enough reading time, and select the specific target for focused zoom. A branding mapping can also be referenced by a YAML filename relative to the workflow.

## Tests

```powershell
python -m pytest
```

The browser tests use installed Chrome. See [architecture](docs/architecture.md) and [implementation plan](PLAN.md) for design and current status.

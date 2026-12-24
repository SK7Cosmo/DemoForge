import json
from pathlib import Path
import subprocess

import typer

from .browser import PlaywrightCapture, explore as explore_page, launch
from .config import load_project
from .render import FFmpegRenderer, ffmpeg_path, validate_output

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)


def fail(error: Exception):
    typer.echo(f"Vouchreel: {error}", err=True)
    raise typer.Exit(1) from error


@app.command()
def init(path: Path = Path("vouchreel.yaml")):
    """Create a starter workflow configuration."""
    if path.exists():
        fail(FileExistsError(path))
    path.write_text("""url: https://example.com
browser_channel: chrome
branding:
  name: My product
opening:
  title: Meet My product
  subtitle: See how it helps you get things done.
closing:
  title: Ready to get started?
  subtitle: Explore My product today.
workflow:
  - action: wait
    caption: Start with a clear view of the application.
    pause: 5
    assertions:
      - kind: visible
        selector: body
""", encoding="utf-8")
    typer.echo(str(path.resolve()))


@app.command()
def validate(project: Path):
    """Validate project YAML and workflow action definitions."""
    try:
        config = load_project(project)
        typer.echo(f"Valid project: {len(config.workflow)} workflow steps; URL {config.url}")
    except Exception as error:
        fail(error)


@app.command()
def explore(project: Path, output: Path = Path("exploration.json")):
    """Inspect interactive elements and the accessibility tree."""
    try:
        result = explore_page(load_project(project))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        typer.echo(f"Discovered {len(result['elements'])} elements: {output.resolve()}")
    except Exception as error:
        fail(error)


@app.command()
def render(project: Path, output: Path = Path("output/demo")):
    """Execute, capture, compose and validate a walkthrough."""
    try:
        config = load_project(project)
        output = output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        # Each run owns a fresh directory to avoid stale evidence.
        if any(output.iterdir()):
            raise ValueError(f"Output directory must be empty: {output}")
        (output / "resolved-project.json").write_text(config.model_dump_json(indent=2), encoding="utf-8")
        typer.echo("Recording browser workflow...")
        captured = PlaywrightCapture().capture(config, output)
        typer.echo(f"Captured {captured.duration:.1f}s; composing video...")
        path = FFmpegRenderer().render(config, captured, output)
        evidence = validate_output(path)
        evidence["steps_passed"] = sum(e.kind == "step_passed" for e in captured.events)
        evidence["assertions_passed"] = sum(e.kind == "assertion_passed" for e in captured.events)
        visual = json.loads((output / "visual-report.json").read_text(encoding="utf-8"))
        evidence["visual"] = {**visual["summary"], "warnings": visual["warnings"],
                              "notes": visual["notes"], "report": "visual-report.json"}
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        typer.echo(json.dumps(evidence, indent=2))
    except Exception as error:
        fail(error)


@app.command()
def doctor(project: Path | None = None):
    """Check local encoder and browser availability."""
    from playwright.sync_api import sync_playwright
    from .config import Card, Project, Action

    try:
        encoder = ffmpeg_path()
        version = subprocess.run([encoder, "-version"], check=True, capture_output=True, text=True)
        typer.echo(version.stdout.splitlines()[0])
        config = load_project(project) if project else Project(
            url="about:blank", browser_channel="chrome",
            opening=Card(title="Test", subtitle="Test"),
            closing=Card(title="Test", subtitle="Test"), workflow=[Action(action="wait")],
        )
        with sync_playwright() as playwright:
            browser = launch(playwright, config)
            typer.echo(f"Chromium {browser.version}: launched successfully")
            browser.close()
    except Exception as error:
        fail(error)

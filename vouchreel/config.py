from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Branding(StrictModel):
    name: str = "Vouchreel"
    accent: str = Field(default="#40D6A4", pattern=r"^#[0-9a-fA-F]{6}$")
    background: str = Field(default="#101C2B", pattern=r"^#[0-9a-fA-F]{6}$")
    foreground: str = Field(default="#FFFFFF", pattern=r"^#[0-9a-fA-F]{6}$")
    font: str = "Arial"
    font_file: str | None = None


class Card(StrictModel):
    eyebrow: str = ""
    title: str
    subtitle: str
    duration: float = Field(default=5, ge=2, le=20)


class Assertion(StrictModel):
    kind: Literal["visible", "hidden", "text", "value", "url"]
    selector: str | None = None
    expected: str | None = None

    @model_validator(mode="after")
    def validate_assertion(self):
        if self.kind != "url" and not self.selector:
            raise ValueError("selector is required for this assertion")
        if self.kind in {"text", "value", "url"} and self.expected is None:
            raise ValueError("expected is required for this assertion")
        return self


class Action(StrictModel):
    action: Literal["navigate", "click", "type", "scroll", "hover", "wait", "select"]
    selector: str | None = None
    text: str | None = None
    url: str | None = None
    scroll_y: int = 500
    caption: str = ""
    chapter: str = ""
    pause: float = Field(default=3, ge=0, le=90)
    zoom: float = Field(default=1.0, ge=1.0, le=1.65)
    highlight: bool = True
    assertions: list[Assertion] = Field(default_factory=list)
    keyframe: bool = False
    # Extra selectors whose descriptors are observed around this step.
    observe: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_action(self):
        if self.action in {"click", "type", "hover", "select"} and not self.selector:
            raise ValueError("selector is required for click, type, hover and select")
        if self.action in {"type", "select"} and self.text is None:
            raise ValueError("text is required for type and select")
        return self


class Visuals(StrictModel):
    cursor: bool = True
    click_indicator: bool = True
    highlight: bool = True
    cursor_duration: float = Field(default=0.65, ge=0.1, le=3)
    transition: float = Field(default=0.5, ge=0.1, le=2)
    camera_margin: float = Field(default=0.08, ge=0, le=0.4)
    camera_min_ratio: float = Field(default=0.32, ge=0.1, le=1.0)
    caption_max_lines: int = Field(default=2, ge=1, le=4)


class CaptureOptions(StrictModel):
    """Privacy-bounded semantic capture. Geometry is always recorded."""

    semantics: Literal["none", "labels", "text"] = "none"
    max_text: int = Field(default=120, ge=0, le=1000)


class Project(StrictModel):
    url: str
    browser_channel: str | None = None
    headless: bool = True
    viewport_width: int = Field(default=1600, ge=800, le=1920)
    viewport_height: int = Field(default=900, ge=450, le=1080)
    timeout_ms: int = Field(default=10000, ge=1000)
    branding: Branding = Field(default_factory=Branding)
    visuals: Visuals = Field(default_factory=Visuals)
    # Element that represents application context (a modal or other layer).
    context_selector: str = "dialog:modal"
    capture: CaptureOptions = Field(default_factory=CaptureOptions)
    opening: Card
    closing: Card
    workflow: list[Action] = Field(min_length=1)


def load_project(path: Path) -> Project:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Project YAML must contain a mapping")
    if isinstance(data.get("url"), str) and not urlparse(data["url"]).scheme:
        data["url"] = (path.parent / data["url"]).resolve().as_uri()
    if isinstance(data.get("branding"), str):
        data["branding"] = yaml.safe_load(
            (path.parent / data["branding"]).read_text(encoding="utf-8")
        )
    project = Project.model_validate(data)
    if project.branding.font_file:
        project.branding.font_file = str(path.parent / project.branding.font_file)
    return project

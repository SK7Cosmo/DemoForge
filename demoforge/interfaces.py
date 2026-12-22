from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .config import Project
from .events import Event


@dataclass
class CaptureResult:
    footage: Path
    events: list[Event]
    duration: float


class CaptureProvider(Protocol):
    def capture(self, project: Project, directory: Path) -> CaptureResult: ...


class Renderer(Protocol):
    def render(self, project: Project, capture: CaptureResult, directory: Path) -> Path: ...


class BrowserEffects(Protocol):
    def install(self, context, project: Project) -> None: ...
    def move(self, page, x: float, y: float) -> None: ...
    def highlight(self, page, box: dict) -> None: ...
    def click(self, page) -> None: ...

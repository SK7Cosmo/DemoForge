from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import time


# The JSONL envelope is unchanged. Schema 2 is additive: a ``capture_meta``
# event marks it, and consumers treat a missing marker as schema 1.
SCHEMA_VERSION = 2


@dataclass
class Event:
    kind: str
    time: float
    step: int | None = None
    data: dict = field(default_factory=dict)


class EventLog:
    def __init__(self, path: Path):
        self.path = path
        self.events: list[Event] = []
        self.started = time.monotonic()
        self.path.write_text("", encoding="utf-8")

    def now(self) -> float:
        return round(time.monotonic() - self.started, 3)

    def align(self) -> None:
        """Restart the clock at a stable moment, such as the first painted page."""
        self.started = time.monotonic()

    def emit(self, kind: str, step: int | None = None, **data) -> Event:
        event = Event(kind, self.now(), step, data)
        self.events.append(event)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
        return event

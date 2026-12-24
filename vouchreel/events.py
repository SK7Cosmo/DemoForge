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
        return self.record(Event(kind, self.now(), step, data))

    def record(self, event: Event) -> Event:
        """Append a prepared event, preserving its data exactly as built."""
        self.events.append(event)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
        return event


def read_events(path) -> list[Event]:
    """Read a JSONL event log back into ``Event`` objects.

    Ordering and JSON payloads are preserved, and Unicode is decoded as UTF-8
    exactly as ``EventLog`` wrote it. Blank lines are ignored. A malformed
    record raises ``ValueError`` naming the file and line instead of silently
    dropping data. Unknown envelope keys are ignored: ``Event`` is the
    contract, not an arbitrary JSON bag.
    """
    log = Path(path)
    events: list[Event] = []
    with log.open("r", encoding="utf-8") as file:
        for number, line in enumerate(file, 1):
            if not line.strip():
                continue
            where = f"{log}:{number}"
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{where}: malformed event JSON: {error.msg}") from error
            if not isinstance(record, dict):
                raise ValueError(f"{where}: event record must be a JSON object")
            kind = record.get("kind")
            if not isinstance(kind, str) or not kind:
                raise ValueError(f"{where}: event kind must be a non-empty string")
            moment = record.get("time")
            if isinstance(moment, bool) or not isinstance(moment, (int, float)):
                raise ValueError(f"{where}: event time must be a number")
            step = record.get("step")
            if step is not None and (isinstance(step, bool) or not isinstance(step, int)):
                raise ValueError(f"{where}: event step must be an integer or null")
            data = record.get("data")
            if data is None:
                data = {}
            elif not isinstance(data, dict):
                raise ValueError(f"{where}: event data must be a JSON object")
            events.append(Event(kind, moment, step, data))
    return events

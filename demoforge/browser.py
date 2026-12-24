from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit, urlunsplit

from playwright.sync_api import expect, sync_playwright

from . import __version__
from .config import Action, Assertion, Project
from .effects import DOMEffects
from .events import Event, EventLog, SCHEMA_VERSION
from .interfaces import BrowserEffects, CaptureResult
from .outcomes import assertion_result, conclusion

# Semantic capture is bounded and best effort. These are privacy policy,
# not user configuration, so they stay constants.
DESCRIBE_TIMEOUT_MS = 500
FORM_CONTROLS = {"input", "select", "textarea"}
SECRET_AUTOCOMPLETE = {
    "one-time-code", "cc-number", "cc-csc", "cc-exp", "cc-exp-month", "cc-exp-year",
}

# URL policy for everything written to the event log. Query, fragment and
# user-info are dropped; origin and path are kept for usefulness.
URL_REDACTION = "<redacted>"
OPAQUE_SCHEMES = {"data", "javascript", "vbscript", "mailto", "tel", "sms"}
URL_IN_TEXT = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>]+")


def launch(playwright, project: Project):
    options = {"headless": project.headless}
    if project.browser_channel:
        options["channel"] = project.browser_channel
    return playwright.chromium.launch(**options)


def viewport(project: Project) -> dict:
    return {"width": project.viewport_width, "height": project.viewport_height}


def check_assertion(page, assertion: Assertion, timeout: int) -> None:
    if assertion.kind == "url":
        expect(page).to_have_url(assertion.expected, timeout=timeout)
        return
    target = expect(page.locator(assertion.selector))
    match assertion.kind:
        case "visible":
            target.to_be_visible(timeout=timeout)
        case "hidden":
            target.to_be_hidden(timeout=timeout)
        case "text":
            target.to_contain_text(assertion.expected, timeout=timeout)
        case "value":
            target.to_have_value(assertion.expected, timeout=timeout)


def framing(page, box: dict | None, context_selector: str = "dialog:modal") -> dict | None:
    """Union a target with the application context so the camera keeps it in view."""
    if box is None:
        return None
    context = page.locator(context_selector)
    if context.count() == 0:
        return None
    layer = context.first.bounding_box()
    if layer is None:
        return None
    x0 = min(box["x"], layer["x"])
    y0 = min(box["y"], layer["y"])
    x1 = max(box["x"] + box["width"], layer["x"] + layer["width"])
    y1 = max(box["y"] + box["height"], layer["y"] + layer["height"])
    return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}


def _sanitize_malformed_url(value: str) -> str:
    """Best-effort policy for URLs the standard parser rejects."""
    base, query_mark, _ = value.partition("?")
    base, fragment_mark, _ = base.partition("#")
    scheme, separator, rest = base.partition("://")
    if separator:
        authority, slash, tail = rest.partition("/")
        authority = authority.rsplit("@", 1)[-1]
        base = f"{scheme}://{authority}{slash}{tail}"
    if query_mark:
        base += f"?{URL_REDACTION}"
    if fragment_mark:
        base += f"#{URL_REDACTION}"
    return base


def sanitize_url(url: str | None) -> str | None:
    """Keep origin and path; redact query, fragment and embedded credentials.

    Path segments are preserved for usefulness but can themselves contain
    sensitive identifiers, so this is a reduction of exposure, not anonymity.
    """
    if url is None:
        return None
    value = str(url).strip()
    if not value:
        return value
    try:
        parts = urlsplit(value)
    except ValueError:
        return _sanitize_malformed_url(value)
    if parts.scheme.lower() in OPAQUE_SCHEMES:
        # Non-hierarchical payloads (data:, javascript:, mailto:, ...) have no
        # meaningful origin or path to keep.
        return f"{parts.scheme}:{URL_REDACTION}"
    try:
        return urlunsplit((
            parts.scheme,
            parts.netloc.rsplit("@", 1)[-1],
            parts.path,
            URL_REDACTION if parts.query else "",
            URL_REDACTION if parts.fragment else "",
        ))
    except ValueError:
        return _sanitize_malformed_url(value)


def sanitize_text(value: str | None) -> str | None:
    """Redact URLs embedded in free-form diagnostic text."""
    if value is None:
        return None
    return URL_IN_TEXT.sub(lambda match: sanitize_url(match.group(0)) or "", str(value))


def clip_text(value: str | None, max_text: int) -> str | None:
    """Collapse whitespace and enforce the configured text-length limit."""
    if value is None or max_text <= 0:
        return None
    collapsed = " ".join(str(value).split())
    return collapsed[:max_text].rstrip() or None


# Conservative sensitive-field hints. Classification is defensive: it lowers
# exposure but is not anonymisation and can have false positives and negatives.
SENSITIVE_INPUT_TYPES = {"password", "email", "tel"}
SENSITIVE_TOKENS = {
    "2fa", "apikey", "auth", "bearer", "csc", "csrf", "cvc", "cvv", "email",
    "iban", "jwt", "mfa", "mobile", "nonce", "otp", "passcode", "passwd",
    "password", "phone", "pin", "pwd", "secret", "sessionid", "ssn", "tel",
    "telephone", "token", "totp", "xsrf",
}
SENSITIVE_PAIRS = {
    ("access", "key"), ("access", "token"), ("account", "number"),
    ("api", "key"), ("api", "token"), ("auth", "token"), ("bearer", "token"),
    ("birth", "date"), ("card", "number"), ("cc", "csc"), ("cc", "exp"),
    ("cc", "number"), ("credit", "card"), ("e", "mail"), ("email", "address"),
    ("one", "time"), ("phone", "number"), ("private", "key"),
    ("routing", "number"), ("secret", "key"), ("security", "code"),
    ("session", "id"), ("session", "token"), ("social", "security"),
    ("verification", "code"), ("zip", "code"),
}


def sensitive_autocomplete(value: str | None) -> bool:
    tokens = set((value or "").lower().split())
    return any("password" in token or token in SECRET_AUTOCOMPLETE for token in tokens)


def field_tokens(raw: dict) -> list[str]:
    """Normalise field hints (camelCase, punctuation) into lowercase words."""
    hints = " ".join(str(raw.get(key) or "") for key in
                     ("type", "name", "id", "autocomplete", "label", "placeholder"))
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", hints)
    return re.findall(r"[a-z0-9]+", spaced.lower())


def sensitive_field(raw: dict) -> bool:
    """Heuristic over type, name, id, autocomplete, label and placeholder."""
    if (raw.get("type") or "").lower() in SENSITIVE_INPUT_TYPES:
        return True
    if sensitive_autocomplete(raw.get("autocomplete")):
        return True
    tokens = field_tokens(raw)
    if any(token in SENSITIVE_TOKENS for token in tokens):
        return True
    return any(pair in SENSITIVE_PAIRS or pair[::-1] in SENSITIVE_PAIRS
               for pair in zip(tokens, tokens[1:]))


def descriptor_value(raw: dict) -> str | None:
    """Form values only, never for sensitive fields."""
    if raw.get("tag") not in FORM_CONTROLS:
        return None
    if sensitive_field(raw):
        return None
    return raw.get("value")


def descriptor(selector: str, count: int = 0, box: dict | None = None,
               visible: bool = False, raw: dict | None = None,
               semantics: str = "none", max_text: int = 120) -> dict:
    """Build the privacy-bounded descriptor documented in docs/architecture.md."""
    present = count > 0
    visible = bool(visible and present)
    result = {
        "selector": selector,
        "count": count,
        "present": present,
        "visible": visible,
        "box": None,
        "tag": None,
        "role": None,
        "label": None,
        "text": None,
        "value": None,
    }
    if visible and box is not None:
        result["box"] = {key: round(float(box[key]), 2)
                         for key in ("x", "y", "width", "height")}
    if not present or raw is None or semantics == "none":
        return result
    result["tag"] = raw.get("tag")
    result["role"] = raw.get("role")
    if not visible:
        # Hidden element text, labels and values are never captured.
        return result
    result["label"] = clip_text(raw.get("label"), max_text)
    secret = sensitive_field(raw)
    if semantics == "text" and not secret:
        result["text"] = clip_text(raw.get("text"), max_text)
    result["value"] = clip_text(descriptor_value(raw), max_text)
    return result


DESCRIBE_SCRIPT = r"""
(el, options) => {
  const tag = el.tagName.toLowerCase();
  const formControl = ['input', 'select', 'textarea'].includes(tag);
  const label = el.getAttribute('aria-label')
    || (el.labels && Array.from(el.labels).map(l => l.innerText).join(' '))
    || el.getAttribute('placeholder') || '';
  const type = tag === 'input' ? (el.getAttribute('type') || 'text').toLowerCase() : null;
  return {
    tag,
    role: el.getAttribute('role'),
    label: options.visible ? label : null,
    text: options.visible ? (el.innerText || '') : null,
    value: options.visible && formControl && type !== 'password' ? el.value : null,
    type,
    autocomplete: el.getAttribute('autocomplete') || '',
    name: el.getAttribute('name') || '',
    id: el.id || '',
    placeholder: el.getAttribute('placeholder') || '',
  };
}
"""


def describe(page, selector: str, semantics: str = "none", max_text: int = 120) -> dict:
    """Best-effort descriptor of the first match. Never raises into the step."""
    try:
        locator = page.locator(selector)
        count = locator.count()
        if count == 0:
            return descriptor(selector)
        first = locator.first
        visible = first.is_visible()
        box = first.bounding_box(timeout=DESCRIBE_TIMEOUT_MS) if visible else None
        raw = None
        if semantics != "none":
            raw = first.evaluate(DESCRIBE_SCRIPT, {"visible": visible},
                                 timeout=DESCRIBE_TIMEOUT_MS)
        return descriptor(selector, count=count, box=box, visible=visible, raw=raw,
                          semantics=semantics, max_text=max_text)
    except Exception:
        # Detached elements, invalid selectors and timeouts degrade to absent.
        return descriptor(selector)


def snapshot(page, step: Action, project: Project) -> dict:
    """Descriptors for every selector the workflow references, plus the URL."""
    options = project.capture
    return {
        "target": (describe(page, step.selector, options.semantics, options.max_text)
                   if step.selector else None),
        "assertions": [
            describe(page, assertion.selector, options.semantics, options.max_text)
            if assertion.selector else None
            for assertion in step.assertions
        ],
        "observed": [
            describe(page, selector, options.semantics, options.max_text)
            for selector in step.observe
        ],
        "context": describe(page, project.context_selector,
                            options.semantics, options.max_text),
        "url": sanitize_url(page.url),
    }


def assertion_expected(assertion: Assertion) -> str | None:
    """Sanitize URL expectations only; other expectations stay untouched."""
    if assertion.kind == "url":
        return sanitize_url(assertion.expected)
    return assertion.expected


def assertion_payload(assertion: Assertion) -> dict:
    """Assertion dump for the event log, with URL expectations sanitized."""
    data = assertion.model_dump()
    data["expected"] = assertion_expected(assertion)
    return data


def capture_metadata(project: Project) -> dict:
    return {
        "schema": SCHEMA_VERSION,
        "tool": "demoforge",
        "version": __version__,
        "viewport": viewport(project),
        "context_selector": project.context_selector,
    }


def _conclusion_descriptors(step: Action, before: dict, after: dict) -> tuple[dict | None, dict | None]:
    """Descriptors a step conclusion compares: the target, else the first assertion."""
    if step.selector:
        return before["target"], after["target"]
    if step.assertions:
        return before["assertions"][0], after["assertions"][0]
    return None, None


def perform(page, step: Action, project: Project, effects: BrowserEffects, log: EventLog, index: int):
    box = None
    target = None
    if step.selector:
        target = page.locator(step.selector)
        target.wait_for(state="visible")
        target.scroll_into_view_if_needed()
        box = target.bounding_box()
        if box is None:
            raise RuntimeError(f"Element has no visible bounding box: {step.selector}")

    before = snapshot(page, step, project)
    log.emit("story_start", index, caption=step.caption, chapter=step.chapter,
             box=box, frame=framing(page, box, project.context_selector), zoom=step.zoom)
    if box:
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        effects.move(page, x, y)
        page.wait_for_timeout(project.visuals.cursor_duration * 1000)
        if step.highlight:
            effects.highlight(page, box)

    match step.action:
        case "navigate":
            page.goto(urljoin(project.url, step.url or project.url), wait_until="domcontentloaded")
        case "click":
            effects.click(page)
            target.click()
        case "type":
            effects.click(page)
            target.fill("")
            target.press_sequentially(step.text, delay=55)
        case "hover":
            target.hover()
        case "select":
            effects.click(page)
            target.select_option(value=step.text)
        case "scroll":
            page.mouse.wheel(0, step.scroll_y)
        case "wait":
            pass
    log.emit("action_performed", index, action=step.action)
    assertion_records = []
    for position, assertion in enumerate(step.assertions, 1):
        started = time.perf_counter()
        check_assertion(page, assertion, project.timeout_ms)
        duration_ms = max(0.0, round((time.perf_counter() - started) * 1000, 3))
        target_descriptor = (describe(page, assertion.selector, project.capture.semantics,
                                      project.capture.max_text)
                             if assertion.selector else None)
        record = assertion_result(index, position, "passed", kind=assertion.kind,
                                  selector=assertion.selector, reason="expectation_met")
        assertion_records.append(record)
        log.emit("assertion_passed", index,
                 id=record["id"], status=record["status"], reason=record["reason"],
                 duration_ms=duration_ms,
                 assertion=assertion_payload(assertion), target=target_descriptor)
    after = snapshot(page, step, project)
    log.emit(
        "outcome_captured", index,
        outcome_id=f"step-{index}",
        phase="completed",
        target={"before": before["target"], "after": after["target"]},
        assertions=[
            {"index": position, "kind": assertion.kind, "selector": assertion.selector,
             "expected": assertion_expected(assertion),
             "before": before["assertions"][position - 1],
             "after": after["assertions"][position - 1],
             "id": assertion_records[position - 1]["id"],
             "status": assertion_records[position - 1]["status"]}
            for position, assertion in enumerate(step.assertions, 1)
        ],
        observed=[
            {"selector": selector, "before": before["observed"][position],
             "after": after["observed"][position]}
            for position, selector in enumerate(step.observe)
        ],
        context={"before": before["context"], "after": after["context"]},
        url={"before": before["url"], "after": after["url"]},
    )
    probe_before, probe_after = _conclusion_descriptors(step, before, after)
    concluded = conclusion(index, assertion_records, before=probe_before, after=probe_after)
    evidence = {
        "observation": "outcome_captured",
        "url": {"before": before["url"], "after": after["url"]},
        "assertions": [record["id"] for record in assertion_records],
    }
    if step.keyframe:
        evidence["keyframe"] = (Path("keyframes") / f"step-{index:02d}.png").as_posix()
    concluded["evidence"] = evidence
    # EventLog.emit reserves ``step`` for the envelope, so the conclusion is
    # recorded as a prepared event to keep its own ``step`` field in the data.
    log.record(Event("outcome_concluded", log.now(), index, concluded))
    page.wait_for_timeout(step.pause * 1000)
    log.emit("story_end", index)


class PlaywrightCapture:
    def __init__(self, effects: BrowserEffects | None = None):
        self.effects = effects or DOMEffects()

    def capture(self, project: Project, directory: Path) -> CaptureResult:
        directory.mkdir(parents=True, exist_ok=True)
        frames = directory / "keyframes"
        frames.mkdir(exist_ok=True)
        with sync_playwright() as playwright:
            browser = launch(playwright, project)
            # Start the event clock at recording start so events and footage share an origin.
            log = EventLog(directory / "events.jsonl")
            context = browser.new_context(
                viewport=viewport(project), device_scale_factor=1,
                record_video_dir=str(directory / "raw"),
                record_video_size=viewport(project),
            )
            context.set_default_timeout(project.timeout_ms)
            self.effects.install(context, project)
            page = context.new_page()
            video = page.video
            current = None
            try:
                page.goto(project.url, wait_until="domcontentloaded")
                # The recorder timeline starts at the first painted page, so align the
                # event clock there rather than at context creation.
                log.align()
                log.emit("capture_meta", **capture_metadata(project))
                log.emit("navigation", url=sanitize_url(page.url))
                for index, step in enumerate(project.workflow, 1):
                    current = index
                    log.emit("step_started", index, action=step.action, selector=step.selector)
                    perform(page, step, project, self.effects, log, index)
                    if step.keyframe:
                        page.screenshot(path=str(frames / f"step-{index:02d}.png"))
                    log.emit("step_passed", index, url=sanitize_url(page.url))
                duration = log.emit("capture_complete").time
            except Exception as error:
                log.emit("step_failed", current, error=sanitize_text(str(error)))
                try:
                    page.screenshot(path=str(directory / "failure.png"), timeout=2000)
                except Exception:
                    pass
                raise
            finally:
                context.close()
                browser.close()
            return CaptureResult(Path(video.path()), log.events, duration)


def explore(project: Project) -> dict:
    with sync_playwright() as playwright:
        browser = launch(playwright, project)
        try:
            page = browser.new_page(viewport=viewport(project))
            page.goto(project.url, wait_until="domcontentloaded", timeout=project.timeout_ms)
            elements = page.locator(
                'a[href], button, input, select, textarea, [role="button"], [role="tab"], [contenteditable="true"]'
            ).evaluate_all("""nodes => nodes.map(e => {
                const r=e.getBoundingClientRect(), s=getComputedStyle(e);
                return {tag:e.tagName.toLowerCase(), id:e.id || null, role:e.getAttribute('role'),
                    label:e.getAttribute('aria-label') || e.getAttribute('placeholder') ||
                        e.innerText || e.labels?.[0]?.innerText || '',
                    test_id:e.getAttribute('data-testid'), href:e.getAttribute('href'),
                    disabled:!!e.disabled || e.getAttribute('aria-disabled')==='true',
                    visible:r.width>0 && r.height>0 && s.visibility!=='hidden',
                    box:{x:r.x,y:r.y,width:r.width,height:r.height}};
            })""")
            return {"url":page.url, "title":page.title(), "viewport":viewport(project),
                    "accessibility":page.locator("body").aria_snapshot(),
                    "elements":elements}
        finally:
            browser.close()

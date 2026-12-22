from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

from .config import Action, Assertion, Project
from .effects import DOMEffects
from .events import EventLog
from .interfaces import BrowserEffects, CaptureResult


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


def framing(page, box: dict | None) -> dict | None:
    """Union a target with an open modal dialog so the camera keeps the dialog in view."""
    if box is None:
        return None
    modal = page.locator("dialog:modal")
    if modal.count() == 0:
        return None
    dialog = modal.first.bounding_box()
    if dialog is None:
        return None
    x0 = min(box["x"], dialog["x"])
    y0 = min(box["y"], dialog["y"])
    x1 = max(box["x"] + box["width"], dialog["x"] + dialog["width"])
    y1 = max(box["y"] + box["height"], dialog["y"] + dialog["height"])
    return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}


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

    log.emit("story_start", index, caption=step.caption, chapter=step.chapter,
             box=box, frame=framing(page, box), zoom=step.zoom)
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
    for assertion in step.assertions:
        check_assertion(page, assertion, project.timeout_ms)
        log.emit("assertion_passed", index, assertion=assertion.model_dump())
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
                log.emit("navigation", url=page.url)
                for index, step in enumerate(project.workflow, 1):
                    current = index
                    log.emit("step_started", index, action=step.action, selector=step.selector)
                    perform(page, step, project, self.effects, log, index)
                    if step.keyframe:
                        page.screenshot(path=str(frames / f"step-{index:02d}.png"))
                    log.emit("step_passed", index, url=page.url)
                duration = log.emit("capture_complete").time
            except Exception as error:
                log.emit("step_failed", current, error=str(error))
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

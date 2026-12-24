from dataclasses import dataclass, fields, replace
from pathlib import Path
import json
import os
import re
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont

from .config import Branding, Card, Project
from .interfaces import CaptureResult


WIDTH, HEIGHT, FPS = 1920, 1080, 30
BODY_TOP = 12
BODY_MAX_WIDTH = 1680
BODY_MAX_HEIGHT = 900
CAPTION_WIDTH = 1560
CAPTION_SIZE = 32
CAPTION_MIN_SIZE = 21
CHAPTER_SIZE = 24
CHAPTER_MIN_SIZE = 17
CAPTION_BOTTOM = 26
CHAPTER_GAP = 8
LINE_HEIGHT = 1.2
HOLD_LIMIT = 0.75
READING_SECONDS_PER_WORD = 0.3
READING_BASE_SECONDS = 1.0


def ffmpeg_path() -> str:
    # VOUCHREEL_FFMPEG is the new name; DEMOFORGE_FFMPEG is kept as a
    # backwards-compatible alias for existing environments.
    configured = (os.environ.get("VOUCHREEL_FFMPEG")
                  or os.environ.get("DEMOFORGE_FFMPEG")
                  or shutil.which("ffmpeg"))
    if configured:
        return configured
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as error:
        raise RuntimeError("FFmpeg not found. Install FFmpeg or vouchreel[ffmpeg].") from error


def run_ffmpeg(directory: Path, arguments: list[str], log: str = "ffmpeg.log") -> str:
    process = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-nostdin", "-y", *arguments],
        cwd=directory, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    with (directory / log).open("a", encoding="utf-8") as file:
        file.write(process.stderr + "\n")
    if process.returncode:
        raise RuntimeError(f"FFmpeg exited {process.returncode}. See {directory / log}\n{process.stderr[-1800:]}")
    return process.stderr


DURATION = re.compile(r"Duration: (\d+):(\d+):([\d.]+)")


def parse_duration(text: str) -> float | None:
    match = DURATION.search(text)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def probe_duration(path: Path) -> float | None:
    process = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return parse_duration(process.stderr)


@dataclass
class Layout:
    ratio: float
    width: int
    height: int
    x: int
    y: int
    band_top: int
    band_height: int


def layout(project: Project) -> Layout:
    ratio = min(BODY_MAX_WIDTH / project.viewport_width, BODY_MAX_HEIGHT / project.viewport_height)
    width = int(project.viewport_width * ratio) // 2 * 2
    height = int(project.viewport_height * ratio) // 2 * 2
    x = (WIDTH - width) // 2
    return Layout(ratio, width, height, x, BODY_TOP, BODY_TOP + height, HEIGHT - BODY_TOP - height)


@dataclass
class Scene:
    start: float
    end: float
    caption: str = ""
    chapter: str = ""
    box: dict | None = None
    zoom: float = 1.0
    frame: dict | None = None


def scenes_from(capture: CaptureResult) -> list[Scene]:
    starts = {e.step: e for e in capture.events if e.kind == "story_start"}
    known = {field.name for field in fields(Scene)} - {"start", "end"}
    scenes = []
    for event in capture.events:
        if event.kind == "story_end" and event.step in starts:
            begin = starts[event.step]
            data = {key: value for key, value in begin.data.items() if key in known}
            scenes.append(Scene(begin.time, event.time, **data))
    return scenes


def hold_scenes(scenes: list[Scene], limit: float | None = None) -> list[Scene]:
    """Keep a caption on screen through the short gap before the next scene."""
    held = []
    for index, scene in enumerate(scenes):
        end = scene.end
        if index + 1 < len(scenes):
            end = max(end, min(scenes[index + 1].start, scene.end + HOLD_LIMIT))
        if limit is not None:
            end = min(end, max(scene.end, limit))
        held.append(replace(scene, end=end))
    return held


def timestamp(seconds: float, ass: bool = False) -> str:
    units = 100 if ass else 1000
    ticks = max(0, round(seconds * units))
    whole, fraction = divmod(ticks, units)
    hours, remainder = divmod(whole, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{'.' if ass else ','}{fraction:0{2 if ass else 3}d}"


def ass_color(hex_color: str) -> str:
    value = hex_color.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        raise ValueError(f"Expected #RRGGBB color, got {hex_color}")
    return f"&H00{value[4:6]}{value[2:4]}{value[:2]}"


def ass_text(value: str) -> str:
    return value.replace("\\", "／").replace("{", "｛").replace("}", "｝")


def ass_block(value: str) -> str:
    return r"\N".join(ass_text(line) for line in value.splitlines())


def font(branding: Branding, size: int, bold: bool = False):
    candidates = [branding.font_file, f"{branding.font}{' Bold' if bold else ''}.ttf",
                  str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / ("arialbd.ttf" if bold else "arial.ttf")),
                  "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    for candidate in candidates:
        if candidate:
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                pass
    return ImageFont.load_default(size=size)


def wrap(draw, value, face, width):
    lines = []
    for paragraph in value.splitlines():
        line = ""
        for word in paragraph.split():
            test = f"{line} {word}".strip()
            if line and draw.textlength(test, font=face) > width:
                lines.append(line)
                line = word
            else:
                line = test
        lines.append(line)
    return "\n".join(lines)


def fit_text(draw, value: str, brand: Branding, width: float, max_lines: int,
             max_height: float, start: int, minimum: int):
    """Largest font size that keeps the wrapped text inside its box."""
    if not value.strip():
        return start, "", 0, 0.0, True
    chosen = (minimum, value, 1, minimum * LINE_HEIGHT)
    for size in range(start, minimum - 1, -1):
        face = font(brand, size)
        wrapped = wrap(draw, value, face, width)
        lines = wrapped.splitlines() or [""]
        height = len(lines) * size * LINE_HEIGHT
        chosen = (size, wrapped, len(lines), height)
        if len(lines) <= max_lines and height <= max_height:
            return size, wrapped, len(lines), height, True
    size, wrapped, lines, height = chosen
    return size, wrapped, lines, height, False


def box_center(box: dict) -> tuple[float, float]:
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def union_box(first: dict, second: dict) -> dict:
    x0 = min(first["x"], second["x"])
    y0 = min(first["y"], second["y"])
    x1 = max(first["x"] + first["width"], second["x"] + second["width"])
    y1 = max(first["y"] + first["height"], second["y"] + second["height"])
    return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}


def framing_box(project: Project, box: dict) -> dict:
    """Target box with a minimum context size and padding, kept inside the viewport."""
    viewport_width, viewport_height = project.viewport_width, project.viewport_height
    margin = project.visuals.camera_margin * min(viewport_width, viewport_height)
    center_x, center_y = box_center(box)
    width = min(max(box["width"], project.visuals.camera_min_ratio * viewport_width) + 2 * margin,
                viewport_width)
    height = min(max(box["height"], project.visuals.camera_min_ratio * viewport_height) + 2 * margin,
                 viewport_height)
    x = min(max(center_x - width / 2, 0), viewport_width - width)
    y = min(max(center_y - height / 2, 0), viewport_height - height)
    return {"x": round(x, 2), "y": round(y, 2), "width": round(width, 2), "height": round(height, 2)}


def fit_zoom(project: Project, frame: dict) -> float:
    return max(1.0, min(project.viewport_width / frame["width"], project.viewport_height / frame["height"]))


def effective_zoom(project: Project, scene: Scene) -> float:
    if scene.zoom <= 1 or not scene.box:
        return 1.0
    frame = framing_box(project, scene.frame or scene.box)
    return max(1.0, min(scene.zoom, fit_zoom(project, frame)))


def crop_rect(project: Project, frame: dict, zoom: float) -> dict:
    viewport_width, viewport_height = project.viewport_width, project.viewport_height
    width, height = viewport_width / zoom, viewport_height / zoom
    center_x, center_y = box_center(frame)
    x = min(max(center_x - width / 2, 0), viewport_width - width)
    y = min(max(center_y - height / 2, 0), viewport_height - height)
    return {"x": round(x, 2), "y": round(y, 2), "width": round(width, 2), "height": round(height, 2)}


def contains(outer: dict, inner: dict, tolerance: float = 0.5) -> bool:
    return (inner["x"] >= outer["x"] - tolerance
            and inner["y"] >= outer["y"] - tolerance
            and inner["x"] + inner["width"] <= outer["x"] + outer["width"] + tolerance
            and inner["y"] + inner["height"] <= outer["y"] + outer["height"] + tolerance)


@dataclass
class Shot:
    start: float
    end: float
    zoom: float
    x: float
    y: float


def camera_shots(project: Project, scenes: list[Scene]) -> list[Shot]:
    shots = []
    for scene in scenes:
        zoom = effective_zoom(project, scene)
        x, y = project.viewport_width / 2, project.viewport_height / 2
        if zoom > 1.0001 and scene.box:
            frame = framing_box(project, scene.frame or scene.box)
            x, y = box_center(frame)
        shots.append(Shot(scene.start, scene.end, zoom, x, y))
    return shots


def _clean(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    cleaned = []
    for time, value in sorted(points, key=lambda point: point[0]):
        if cleaned and abs(time - cleaned[-1][0]) < 1e-6:
            cleaned[-1] = (time, value)
        else:
            cleaned.append((time, value))
    return cleaned


def camera_keyframes(project: Project, scenes: list[Scene]):
    """Zoom and focal-point keyframes. Adjacent shots hold the zoom instead of dipping to 1."""
    shots = camera_shots(project, scenes)
    transition = project.visuals.transition
    zoom = [(0.0, 1.0)]
    x = [(0.0, project.viewport_width / 2)]
    y = [(0.0, project.viewport_height / 2)]
    for shot in shots:
        ramp = min(transition, max(0.05, (shot.end - shot.start) / 2))
        zoom.append((shot.start, zoom[-1][1]))
        zoom.append((shot.start + ramp, shot.zoom))
        x.append((shot.start, x[-1][1]))
        y.append((shot.start, y[-1][1]))
        x.append((shot.start + ramp, shot.x))
        y.append((shot.start + ramp, shot.y))
    if zoom[-1][1] > 1.0001:
        end = shots[-1].end
        ramp = min(transition, max(0.05, shots[-1].end - shots[-1].start))
        zoom.append((end, zoom[-1][1]))
        zoom.append((end + ramp, 1.0))
    return _clean(zoom), _clean(x), _clean(y)


def ease_expression(points: list[tuple[float, float]]) -> str:
    points = _clean(points)
    if len(points) < 2:
        return f"{points[0][1]:.5f}"
    expression = f"{points[-1][1]:.5f}"
    for (start, first), (end, second) in reversed(list(zip(points, points[1:]))):
        frame_start, frame_end = start * FPS, end * FPS
        span = frame_end - frame_start
        if span < 0.5:
            continue
        if abs(second - first) < 1e-6:
            value = f"{first:.5f}"
        else:
            value = (f"({first:.5f}+({second - first:.5f})*(0.5-0.5*cos(PI*"
                     f"max(0,min(1,(on-{frame_start:.2f})/{span:.2f})))))")
        expression = f"if(between(on,{frame_start:.2f},{frame_end:.2f}),{value},{expression})"
    return expression


def zoom_expressions(project: Project, scenes: list[Scene]):
    zoom, x, y = camera_keyframes(project, scenes)
    z_expression = ease_expression(zoom)
    x_expression = ease_expression(x)
    y_expression = ease_expression(y)
    # Clamp the focal point to an in-bounds crop throughout the zoom.
    return (z_expression,
            f"max(0,min(iw-iw/zoom,({x_expression})-iw/(2*zoom)))",
            f"max(0,min(ih-ih/zoom,({y_expression})-ih/(2*zoom)))")


@dataclass
class CaptionPlan:
    step: int
    chapter: str
    chapter_size: int
    chapter_margin: int
    caption: str
    caption_size: int
    caption_lines: int
    caption_height: float
    caption_width: float
    overflow: bool


def plan_captions(project: Project, scenes: list[Scene]) -> list[CaptionPlan]:
    info = layout(project)
    draw = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    chapter_room = CHAPTER_SIZE * LINE_HEIGHT
    available = max(40, info.band_height - CAPTION_BOTTOM - chapter_room - CHAPTER_GAP)
    plans = []
    for index, scene in enumerate(scenes, 1):
        chapter_size, chapter, _, _, _ = fit_text(
            draw, scene.chapter, project.branding, CAPTION_WIDTH, 1, chapter_room * 1.6,
            CHAPTER_SIZE, CHAPTER_MIN_SIZE)
        size, caption, lines, height, fits = fit_text(
            draw, scene.caption, project.branding, CAPTION_WIDTH,
            project.visuals.caption_max_lines, available, CAPTION_SIZE, CAPTION_MIN_SIZE)
        face = font(project.branding, size)
        width = max((draw.textlength(line, font=face) for line in caption.splitlines()), default=0.0)
        plans.append(CaptionPlan(
            step=index, chapter=chapter, chapter_size=chapter_size,
            chapter_margin=int(round(CAPTION_BOTTOM + height + CHAPTER_GAP)),
            caption=caption, caption_size=size, caption_lines=lines,
            caption_height=height, caption_width=width, overflow=not fits,
        ))
    return plans


def export_subtitles(project: Project, scenes: list[Scene], directory: Path) -> list[CaptionPlan]:
    brand = project.branding
    foreground, accent, background = map(ass_color, [brand.foreground, brand.accent, brand.background])
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Chapter,{brand.font},{CHAPTER_SIZE},{accent},{accent},{background},{background},-1,0,0,0,100,100,1,0,1,0,0,2,120,120,120,1
Style: Caption,{brand.font},{CAPTION_SIZE},{foreground},{foreground},{background},{background},0,0,0,0,100,100,0,0,1,0,0,2,120,120,{CAPTION_BOTTOM},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    plans = plan_captions(project, scenes)
    ass = [header]
    srt = []
    for plan, scene in zip(plans, scenes):
        start, end = timestamp(scene.start, True), timestamp(scene.end, True)
        if plan.chapter:
            ass.append(f"Dialogue: 0,{start},{end},Chapter,,0,0,{plan.chapter_margin},,"
                       f"{{\\fs{plan.chapter_size}}}{ass_block(plan.chapter)}\n")
        if plan.caption:
            ass.append(f"Dialogue: 0,{start},{end},Caption,,0,0,{CAPTION_BOTTOM},,"
                       f"{{\\fs{plan.caption_size}}}{ass_block(plan.caption)}\n")
        if scene.caption:
            srt.append(f"{len(srt)+1}\n"
                       f"{timestamp(scene.start + project.opening.duration)} --> "
                       f"{timestamp(scene.end + project.opening.duration)}\n{scene.caption}\n")
    (directory / "captions.ass").write_text("".join(ass), encoding="utf-8")
    (directory / "walkthrough.srt").write_text("\n".join(srt), encoding="utf-8")
    return plans


def card_layout(draw, card: Card, brand: Branding):
    title = card.title
    title_size, title_bottom = 88, 360.0
    subtitle, body_size, bottom = card.subtitle, 45, 360.0
    for size in range(88, 55, -4):
        face = font(brand, size, True)
        title = wrap(draw, card.title, face, 1690)
        title_bottom = draw.multiline_textbbox((100, 360), title, font=face, spacing=12)[3]
        for body in range(45, 29, -3):
            body_face = font(brand, body)
            subtitle = wrap(draw, card.subtitle, body_face, 1570)
            bottom = draw.multiline_textbbox((100, title_bottom + 38), subtitle,
                                             font=body_face, spacing=12)[3]
            if bottom <= 900:
                return size, title, title_bottom, body, subtitle, bottom
    return title_size, title, title_bottom, body_size, subtitle, bottom


def make_card(card: Card, brand: Branding, path: Path) -> dict:
    image = Image.new("RGB", (WIDTH, HEIGHT), brand.background)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((100, 92, 156, 148), radius=16, fill=brand.accent)
    draw.line((116, 121, 127, 132, 143, 110), fill=brand.background, width=6, joint="curve")
    draw.text((175, 102), brand.name, font=font(brand, 34, True), fill=brand.foreground)
    draw.line((100, 188, 1820, 188), fill=brand.accent, width=2)
    draw.text((100, 300), card.eyebrow.upper(), font=font(brand, 30, True), fill=brand.accent)
    title_size, title, title_bottom, body_size, subtitle, bottom = card_layout(draw, card, brand)
    draw.multiline_text((100, 360), title, font=font(brand, title_size, True),
                        fill=brand.foreground, spacing=12)
    draw.multiline_text((100, title_bottom + 38), subtitle, font=font(brand, body_size),
                        fill=brand.foreground, spacing=12)
    draw.rounded_rectangle((100, 945, 420, 955), radius=5, fill=brand.accent)
    image.save(path)
    return {"title_size": title_size, "subtitle_size": body_size,
            "bottom": round(bottom, 1), "overflow": bottom > 900}


def diagnose(project: Project, scenes: list[Scene], capture: CaptureResult,
             plans: list[CaptionPlan], cards: dict) -> dict:
    info = layout(project)
    warnings: list[str] = []
    notes: list[str] = []
    entries = []
    previous_end = None
    idle = 0.0
    for index, (scene, plan) in enumerate(zip(scenes, plans), 1):
        duration = scene.end - scene.start
        entry = {"step": index, "start": round(scene.start, 3), "end": round(scene.end, 3),
                 "duration": round(duration, 3)}
        if scene.box:
            frame = framing_box(project, scene.frame or scene.box)
            zoom = effective_zoom(project, scene)
            crop = crop_rect(project, frame, zoom)
            entry["camera"] = {
                "requested_zoom": scene.zoom,
                "effective_zoom": round(zoom, 3),
                "frame": {key: round(value, 2) for key, value in frame.items()},
                "crop": crop,
                "frame_visible": contains(crop, frame),
                "target_visible": contains(crop, scene.box),
            }
            if scene.zoom > zoom + 1e-3:
                notes.append(f"Step {index}: requested zoom {scene.zoom:.2f} limited to {zoom:.2f} "
                             "to keep the framed target in view.")
            if not contains(crop, scene.box):
                warnings.append(f"Step {index}: target box falls outside the camera crop.")
        entry["caption"] = {"size": plan.caption_size, "lines": plan.caption_lines,
                            "width": round(plan.caption_width, 1),
                            "chapter_size": plan.chapter_size, "overflow": plan.overflow}
        if plan.overflow:
            warnings.append(f"Step {index}: caption needs more room than the caption band "
                            f"provides at {plan.caption_size}px.")
        words = len(scene.caption.split())
        needed = READING_BASE_SECONDS + READING_SECONDS_PER_WORD * words
        if scene.caption and duration + 0.05 < needed:
            warnings.append(f"Step {index}: {duration:.2f}s may be too short for {words} words "
                            f"(about {needed:.1f}s at a comfortable reading pace).")
        if previous_end is not None:
            gap = max(0.0, scene.start - previous_end)
            entry["gap"] = round(gap, 3)
            idle += gap
            if gap > 1.0:
                notes.append(f"Step {index}: {gap:.2f}s of idle time before this scene.")
        previous_end = scene.end
        entries.append(entry)
    for name, report in cards.items():
        if report["overflow"]:
            warnings.append(f"The {name} card text overflows its safe area "
                            f"({report['bottom']:.0f}px).")
    return {
        "viewport": [project.viewport_width, project.viewport_height],
        "composition": {"body": [info.width, info.height], "offset": [info.x, info.y],
                        "scale": round(info.ratio, 4), "caption_band": info.band_height},
        "story_seconds": round(scenes[-1].end if scenes else 0.0, 3),
        "capture_seconds": round(capture.duration, 3),
        "idle_seconds": round(idle, 3),
        "cards": cards,
        "scenes": entries,
        "warnings": warnings,
        "notes": notes,
        "summary": {
            "scenes": len(entries),
            "zoomed": sum(1 for entry in entries
                          if entry.get("camera", {}).get("effective_zoom", 1) > 1.0),
            "camera_limited": sum(1 for entry in entries
                                  if entry.get("camera", {}).get("requested_zoom", 1)
                                  > entry.get("camera", {}).get("effective_zoom", 1) + 1e-3),
            "caption_overflow": sum(1 for plan in plans if plan.overflow),
            "warnings": len(warnings),
        },
    }


ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", "-threads", "4"]


class FFmpegRenderer:
    def render(self, project: Project, capture: CaptureResult, directory: Path) -> Path:
        directory = directory.resolve()
        raw = scenes_from(capture)
        scenes = hold_scenes(raw, capture.duration)
        plans = export_subtitles(project, scenes, directory)
        bg = project.branding.background
        color = "0x" + bg.lstrip("#")
        transition = project.visuals.transition
        cards = {}
        for name, card in [("opening", project.opening), ("closing", project.closing)]:
            cards[name] = make_card(card, project.branding, directory / f"{name}.png")
            fade = min(transition, card.duration / 3)
            run_ffmpeg(directory, ["-loop", "1", "-framerate", str(FPS), "-i", f"{name}.png",
                "-t", str(card.duration), "-vf",
                f"fade=t=in:d={fade}:color={color},fade=t=out:st={card.duration-fade}:d={fade}:color={color}",
                *ENCODE, f"{name}.mp4"])
        info = layout(project)
        visual = diagnose(project, raw, capture, plans, cards)
        visual["caption_hold_seconds"] = round(sum(held.end - scene.end
                                                  for held, scene in zip(scenes, raw)), 3)
        (directory / "visual-report.json").write_text(json.dumps(visual, indent=2), encoding="utf-8")
        z, x, y = zoom_expressions(project, scenes)
        filters = (
            f"fps={FPS},zoompan=z='{z}':x='{x}':y='{y}':d=1:s={info.width}x{info.height}:fps={FPS},"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:{info.y}:color={color},ass=captions.ass,"
            f"fade=t=in:d={transition}:color={color}"
        )
        # End the body after the final reading pause, fading over the recorder tail
        # instead of cutting into the last scene. Recorder padding is never shown.
        story_end = max((scene.end for scene in scenes), default=capture.duration)
        recording = probe_duration(capture.footage)
        if recording and recording > story_end + 0.1:
            body_end = min(story_end + transition, recording)
            fade_start = story_end
        else:
            body_end = capture.duration
            fade_start = max(0.0, body_end - transition)
        fade = max(0.1, body_end - fade_start)
        filters += f",fade=t=out:st={fade_start:.3f}:d={fade:.3f}:color={color}"
        run_ffmpeg(directory, ["-i", str(capture.footage.resolve()), "-filter_threads", "4",
            "-vf", filters, "-t", f"{body_end:.3f}", *ENCODE, "body.mp4"])
        (directory / "segments.txt").write_text("file 'opening.mp4'\nfile 'body.mp4'\nfile 'closing.mp4'\n")
        run_ffmpeg(directory, ["-f", "concat", "-safe", "0", "-i", "segments.txt",
            "-c", "copy", "-movflags", "+faststart", "walkthrough.mp4"])
        return directory / "walkthrough.mp4"


def validate_output(path: Path) -> dict:
    path = path.resolve()
    result = run_ffmpeg(path.parent, ["-i", str(path), "-map", "0:v:0", "-f", "null", "-"],
                        log="validation.log")
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", result)
    video_line = next((line for line in result.splitlines() if "Stream #" in line and "Video:" in line), "")
    if not duration or not re.search(r"1920x1080", video_line) or not re.search(r"\b30 fps", video_line):
        raise RuntimeError(f"Output does not match 1920x1080 at 30 FPS: {video_line}")
    hours, minutes, seconds = map(float, duration.groups())
    return {"path": str(path), "duration_seconds": hours*3600+minutes*60+seconds,
            "resolution": [WIDTH, HEIGHT], "fps": FPS, "decode": "passed",
            "bytes": path.stat().st_size}

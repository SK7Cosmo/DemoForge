from dataclasses import dataclass
from pathlib import Path
import os
import re
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont

from .config import Branding, Card, Project
from .interfaces import CaptureResult


WIDTH, HEIGHT, FPS = 1920, 1080, 30


def ffmpeg_path() -> str:
    configured = os.environ.get("DEMOFORGE_FFMPEG") or shutil.which("ffmpeg")
    if configured:
        return configured
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as error:
        raise RuntimeError("FFmpeg not found. Install FFmpeg or demoforge[ffmpeg].") from error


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


@dataclass
class Scene:
    start: float
    end: float
    caption: str
    chapter: str
    box: dict | None
    zoom: float


def scenes_from(capture: CaptureResult) -> list[Scene]:
    starts = {e.step: e for e in capture.events if e.kind == "story_start"}
    scenes = []
    for event in capture.events:
        if event.kind == "story_end" and event.step in starts:
            begin = starts[event.step]
            scenes.append(Scene(begin.time, event.time, **begin.data))
    return scenes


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
    return value.replace("\\", "／").replace("{", "｛").replace("}", "｝").replace("\n", r"\N")


def export_subtitles(project: Project, scenes: list[Scene], directory: Path):
    brand = project.branding
    foreground, accent, background = map(ass_color, [brand.foreground, brand.accent, brand.background])
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Chapter,{brand.font},24,{accent},{accent},{background},{background},-1,0,0,0,100,100,1,0,1,0,0,8,100,100,963,1
Style: Caption,{brand.font},32,{foreground},{foreground},{background},{background},0,0,0,0,100,100,0,0,1,0,0,8,100,100,993,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass = [header]
    srt = []
    for scene in scenes:
        for style, value in [("Chapter", scene.chapter), ("Caption", scene.caption)]:
            if value:
                ass.append(f"Dialogue: 0,{timestamp(scene.start, True)},{timestamp(scene.end, True)},{style},,0,0,0,,{ass_text(value)}\n")
        if scene.caption:
            start = timestamp(scene.start + project.opening.duration)
            end = timestamp(scene.end + project.opening.duration)
            srt.append(f"{len(srt)+1}\n{start} --> {end}\n{scene.caption}\n")
    (directory / "captions.ass").write_text("".join(ass), encoding="utf-8")
    (directory / "walkthrough.srt").write_text("\n".join(srt), encoding="utf-8")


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


def make_card(card: Card, brand: Branding, path: Path):
    image = Image.new("RGB", (WIDTH, HEIGHT), brand.background)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((100, 92, 156, 148), radius=16, fill=brand.accent)
    draw.line((116, 121, 127, 132, 143, 110), fill=brand.background, width=6, joint="curve")
    draw.text((175, 102), brand.name, font=font(brand, 34, True), fill=brand.foreground)
    draw.line((100, 188, 1820, 188), fill=brand.accent, width=2)
    draw.text((100, 300), card.eyebrow.upper(), font=font(brand, 30, True), fill=brand.accent)
    title_font = font(brand, 88, True)
    title = wrap(draw, card.title, title_font, 1690)
    draw.multiline_text((100, 360), title, font=title_font, fill=brand.foreground, spacing=12)
    bottom = draw.multiline_textbbox((100, 360), title, font=title_font, spacing=12)[3]
    body_font = font(brand, 45)
    draw.multiline_text((100, bottom + 38), wrap(draw, card.subtitle, body_font, 1570),
                        font=body_font, fill=brand.foreground, spacing=12)
    draw.rounded_rectangle((100, 945, 420, 955), radius=5, fill=brand.accent)
    image.save(path)


def zoom_expressions(project: Project, scenes: list[Scene]):
    zoom = "1"
    center_x = "iw/2"
    center_y = "ih/2"
    for scene in reversed(scenes):
        if scene.zoom <= 1 or not scene.box or scene.end <= scene.start:
            continue
        start, end = scene.start * FPS, scene.end * FPS
        ramp = min(project.visuals.transition * FPS, (end-start)/2)
        box = scene.box
        amount = (f"1+{scene.zoom-1:.4f}*(0.5-0.5*cos(PI*"
                  f"max(0,min(1,min((on-{start:.2f})/{ramp:.2f},({end:.2f}-on)/{ramp:.2f})))))")
        interval = f"between(on,{start:.2f},{end:.2f})"
        zoom = f"if({interval},{amount},{zoom})"
        x = (box["x"] + box["width"]/2) / project.viewport_width
        y = (box["y"] + box["height"]/2) / project.viewport_height
        center_x = f"if({interval},iw*{x:.5f},{center_x})"
        center_y = f"if({interval},ih*{y:.5f},{center_y})"
    # Clamp the focal point to an in-bounds crop throughout the zoom.
    return zoom, f"max(0,min(iw-iw/zoom,({center_x})-iw/(2*zoom)))", f"max(0,min(ih-ih/zoom,({center_y})-ih/(2*zoom)))"


ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", "-threads", "4"]


class FFmpegRenderer:
    def render(self, project: Project, capture: CaptureResult, directory: Path) -> Path:
        directory = directory.resolve()
        scenes = scenes_from(capture)
        export_subtitles(project, scenes, directory)
        bg = project.branding.background
        color = "0x" + bg.lstrip("#")
        transition = project.visuals.transition
        for name, card in [("opening", project.opening), ("closing", project.closing)]:
            make_card(card, project.branding, directory / f"{name}.png")
            fade = min(transition, card.duration/3)
            run_ffmpeg(directory, ["-loop", "1", "-framerate", str(FPS), "-i", f"{name}.png",
                "-t", str(card.duration), "-vf",
                f"fade=t=in:d={fade}:color={color},fade=t=out:st={card.duration-fade}:d={fade}:color={color}",
                *ENCODE, f"{name}.mp4"])
        z, x, y = zoom_expressions(project, scenes)
        ratio = min(1680/project.viewport_width, 944/project.viewport_height)
        width = int(project.viewport_width * ratio) // 2 * 2
        height = int(project.viewport_height * ratio) // 2 * 2
        filters = (
            f"fps={FPS},zoompan=z='{z}':x='{x}':y='{y}':d=1:s={width}x{height}:fps={FPS},"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:10:color={color},ass=captions.ass,"
            f"fade=t=in:d={transition}:color={color},"
            f"fade=t=out:st={max(0,capture.duration-transition)}:d={transition}:color={color}"
        )
        # Drop recorder shutdown padding so the fade ends with the story.
        run_ffmpeg(directory, ["-i", str(capture.footage.resolve()), "-filter_threads", "4",
            "-vf", filters, "-t", str(capture.duration), *ENCODE, "body.mp4"])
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

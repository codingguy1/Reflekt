"""Render each style to an MP4 and a contact sheet, with a scripted pointer.

Usage: python -m launch_screen.capture [--seconds 9] [--styles beam,ball]
"""

import argparse
import math
import subprocess
import sys
import time
from pathlib import Path

from OpenGL import GL as gl
from PIL import Image
from PyQt6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurfaceFormat

from .renderer import Renderer
from .styles import STYLES

OUT = Path(__file__).parent / "out"


def slug(cls):
    return cls.name.lower().replace(" ", "_")


def scripted_pointer(style, t):
    """Stay centred during the intro, then wander so the interaction shows on video."""
    begin = style.duration + 0.2
    if t < begin:
        return (0.0, 0.0)
    u = t - begin
    ease = min(u / 0.8, 1.0)
    return (0.62 * math.sin(u * 1.5) * ease, 0.34 * math.sin(u * 2.3 + 0.6) * ease)


def capture(renderer, cls, w, h, fps, seconds, no_input=False):
    style = cls()
    video_path = OUT / f"{slug(cls)}{'_clean' if no_input else ''}.mp4"
    ffmpeg = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-vf", "vflip",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(video_path),
        ],
        stdin=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    frames = int(seconds * fps)
    sheet_every = max(1, frames // 12)
    stills = []
    throw_at = {} if no_input else {
        style.duration + 0.5: (0.1, 0.1),
        style.duration + 1.4: (-0.45, -0.05),
        style.duration + 2.2: (0.55, 0.05),
    }
    begun = time.perf_counter()
    for frame in range(frames):
        t = frame / fps
        for when in list(throw_at):
            if t >= when:
                style.click(*throw_at.pop(when))
        pointer = (0.0, 0.0) if no_input else scripted_pointer(style, t)
        state = style.update(1 / fps, pointer, w / h)
        renderer.render(w, h, state, aa=2)
        gl.glFinish()
        data = gl.glReadPixels(0, 0, w, h, gl.GL_RGB, gl.GL_UNSIGNED_BYTE)
        ffmpeg.stdin.write(data)
        if frame % sheet_every == 0:
            image = Image.frombytes("RGB", (w, h), data).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            stills.append(image)
    ffmpeg.stdin.close()
    ffmpeg.wait()
    per_frame = (time.perf_counter() - begun) / frames * 1000
    print(f"{cls.name}: {frames} frames, {per_frame:.0f} ms/frame -> {video_path}", flush=True)

    columns = 4
    thumb = (640, 360)
    rows = math.ceil(len(stills) / columns)
    sheet = Image.new("RGB", (columns * thumb[0], rows * thumb[1]))
    for i, still in enumerate(stills):
        sheet.paste(still.resize(thumb, Image.Resampling.LANCZOS), ((i % columns) * thumb[0], (i // columns) * thumb[1]))
    sheet.save(OUT / f"{slug(cls)}_sheet.png")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--styles", default="")
    parser.add_argument("--no-input", action="store_true", help="Leave out the scripted mouse and clicks")
    args = parser.parse_args()

    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QGuiApplication(sys.argv)
    surface = QOffscreenSurface()
    surface.setFormat(fmt)
    surface.create()
    context = QOpenGLContext()
    context.setFormat(fmt)
    if not context.create() or not context.makeCurrent(surface):
        raise SystemExit("Could not create an OpenGL 3.3 context.")

    OUT.mkdir(exist_ok=True)
    renderer = Renderer()
    print("GPU:", renderer.gpu_name, flush=True)
    wanted = {s.strip().lower() for s in args.styles.split(",") if s.strip()}
    for cls in STYLES:
        if not wanted or any(w in slug(cls) for w in wanted):
            capture(renderer, cls, args.width, args.height, args.fps, args.seconds, args.no_input)
    context.doneCurrent()
    del app


if __name__ == "__main__":
    main()

"""Final-quality render of one launch style, offscreen.

Every output frame averages several sub-frames spread across the frame's time
(motion blur), and each sub-frame takes 4 samples per pixel. Logos are drawn at
the output resolution so the crossfade stays sharp.

Usage (from the assets folder):
  python -m launch_screen.render_hq [--style logo_flat] [--width 3840 --height 2160]
                                    [--fps 60] [--seconds 8] [--motion 4]
"""

import argparse
import subprocess
import sys
import time

import numpy as np
from OpenGL import GL as gl
from PIL import Image
from PyQt6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurfaceFormat

from .capture import OUT, slug
from .renderer import Renderer
from .styles import STYLES

STILL_TIMES = (0.6, 1.2, 2.2, 3.6, 4.8, 7.5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--style", default="logo_flat")
    parser.add_argument("--width", type=int, default=3840)
    parser.add_argument("--height", type=int, default=2160)
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--motion", type=int, default=4, help="Sub-frames averaged per frame")
    args = parser.parse_args()
    w, h, fps, subs = args.width, args.height, args.fps, max(args.motion, 1)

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

    cls = next(c for c in STYLES if slug(c) == args.style.lower().replace(" ", "_"))
    OUT.mkdir(exist_ok=True)
    renderer = Renderer()
    renderer.logo_height = h
    print("GPU:", renderer.gpu_name, flush=True)

    name = f"{slug(cls)}_hq_{h}p{fps}"
    video_path = OUT / f"{name}.mp4"
    ffmpeg = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-vf", "vflip",
            "-c:v", "libx264", "-preset", "slow", "-crf", "12", "-tune", "film",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video_path),
        ],
        stdin=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

    style = cls()
    frames = int(args.seconds * fps)
    stills = {round(t * fps): t for t in STILL_TIMES if t < args.seconds}
    acc = np.zeros((h, w, 3), dtype=np.float32)
    begun = time.perf_counter()
    for frame in range(frames):
        acc[:] = 0.0
        for _ in range(subs):
            state = style.update(1 / (fps * subs), (0.0, 0.0), w / h)
            renderer.render(w, h, state, aa=4)
            gl.glFinish()
            data = gl.glReadPixels(0, 0, w, h, gl.GL_RGB, gl.GL_UNSIGNED_BYTE)
            acc += np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3)
        out = np.clip(acc / subs + 0.5, 0, 255).astype(np.uint8)
        ffmpeg.stdin.write(out.tobytes())
        if frame in stills:
            Image.fromarray(out[::-1]).save(OUT / f"{name}_{stills[frame]:.1f}s.png")
        if frame % fps == 0:
            spent = time.perf_counter() - begun
            left = spent / (frame + 1) * (frames - frame - 1)
            print(f"frame {frame}/{frames}, about {left / 60:.1f} min left", flush=True)
    ffmpeg.stdin.close()
    ffmpeg.wait()
    print(f"Done in {(time.perf_counter() - begun) / 60:.1f} min -> {video_path}", flush=True)
    context.doneCurrent()
    del app


if __name__ == "__main__":
    main()

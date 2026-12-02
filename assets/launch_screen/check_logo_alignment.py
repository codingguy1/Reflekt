"""Measure how exactly the flat logo lands on the 3D word, offscreen.

Renders the 3D word at the moment it has lined up (with no logo mixed in) and the logo
at the same resolution, then compares each letter's edges in pixels.
Usage: python -m launch_screen.check_logo_alignment [--4k]
"""

import sys
from pathlib import Path

import numpy as np
from OpenGL import GL as gl
from PIL import Image
from PyQt6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurfaceFormat

from . import geometry as g
from .logos import render_logo
from .renderer import Renderer
from .styles import LogoFlat

W, H = (3840, 2160) if "--4k" in sys.argv else (2560, 1440)
OUT = Path(__file__).parent / "out"


def letter_boxes(mask):
    """Left, right, top and bottom of each letter, found from where the letters are."""
    scale = 2.9 / 8.2 * (H / 2)
    boxes = []
    for i in range(len(g.WORD)):
        x0 = int(W / 2 + (g.OFFSETS[i] - 0.13) * scale)
        x1 = int(W / 2 + (g.OFFSETS[i] + g.WIDTHS[i] + 0.13) * scale)
        # Stop above the floor reflection, which starts just below the letters.
        y1 = int(H / 2 + 0.71 * scale * 1.02)
        region = mask[: y1, x0:x1]
        ys, xs = np.nonzero(region)
        boxes.append((x0 + xs.min(), x0 + xs.max(), ys.min(), ys.max()))
    return boxes


def main():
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

    renderer = Renderer()
    style = LogoFlat()
    state = None
    while style.t < LogoFlat.SETTLE_END + 0.05:
        state = style.update(1 / 60, (0.0, 0.0), W / H)
    state["uLogoMix"] = 0.0
    renderer.render(W, H, state, aa=2)
    gl.glFinish()
    raw = gl.glReadPixels(0, 0, W, H, gl.GL_RGB, gl.GL_UNSIGNED_BYTE)
    word = np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3)[::-1]

    image = render_logo("flat", H)
    bits = image.bits()
    bits.setsize(image.sizeInBytes())
    logo = np.frombuffer(bytes(bits), dtype=np.uint8).reshape(H, W, 4)[:, :, :3]

    word_mask = word.max(axis=2) > 28
    logo_mask = logo.max(axis=2) > 28
    worst = 0
    # Only outer edges can be compared. On the side facing the screen's centre you see the
    # letter's depth, which a flat logo doesn't have. The bottom edge is rounded away from
    # the light, so it reads as dark; with a level camera it mirrors the top edge.
    for i, (char, a, b) in enumerate(zip(g.WORD, letter_boxes(word_mask), letter_boxes(logo_mask))):
        outer = 0 if g.CENTERS[i] < 0 else 1
        side = int(a[outer]) - int(b[outer])
        top = int(a[2]) - int(b[2])
        worst = max(worst, abs(side), abs(top))
        print(f"{char}: outer edge {int(a[outer])} vs {int(b[outer])} ({side:+d}), top {int(a[2])} vs {int(b[2])} ({top:+d})")
    print(f"Largest edge difference: {worst} px at {W}x{H}")

    OUT.mkdir(exist_ok=True)
    overlay = np.zeros((H, W, 3), dtype=np.uint8)
    overlay[:, :, 0] = word.max(axis=2)
    overlay[:, :, 1] = logo.max(axis=2)
    overlay[:, :, 2] = logo.max(axis=2)
    Image.fromarray(overlay).crop((100, 400, W - 100, 1040)).save(OUT / "alignment_overlay.png")
    context.doneCurrent()
    del app


if __name__ == "__main__":
    main()

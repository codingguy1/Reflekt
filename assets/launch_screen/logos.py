"""2D logo mockups, drawn from the same letter geometry as the 3D word.

Every logo sits on pure black, the same background a Pepper's cone needs. The flat logo
is all white. The others keep the K's two rays in the beam's light blue.
"""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QTransform

from . import geometry as g
from .styles import CAM_Z, FOCAL

WIDTH, HEIGHT = 2560, 1440
INK = QColor("#EDF2F7")
RAY = QColor("#6FC4FF")
STAGE = QColor("#000000")

# Pixels per world unit at the depth of the 3D word's outer edge, seen by the same camera
# (its front face at 0.16, less the 0.016 rounding on its edges). A logo at this scale
# lands right on top of the 3D word once that word is flat-on.
SILHOUETTE_Z = 0.16 - 0.016
WORD_SCALE = FOCAL / (CAM_Z - SILHOUETTE_Z) * (HEIGHT / 2)


def _polygon(a, b, half):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length * half, dx / length * half
    return QPolygonF([
        QPointF(a[0] + nx, a[1] + ny),
        QPointF(b[0] + nx, b[1] + ny),
        QPointF(b[0] - nx, b[1] - ny),
        QPointF(a[0] - nx, a[1] - ny),
    ])


def _shape(strokes, half, width):
    """Join strokes into one outline, trimmed to the letter height."""
    path = QPainterPath()
    for a, b in strokes:
        piece = QPainterPath()
        piece.addPolygon(_polygon(a, b, half))
        piece.closeSubpath()
        path = path.united(piece)
    trim = QPainterPath()
    trim.addRect(QRectF(-1.0, -g.TOP, width + 2.0, 2 * g.TOP))
    return path.intersected(trim)


def _snap(point, width, half):
    """Move a stroke from the bold layout to the edges of the letter for a thin weight."""
    x, y = point
    bold = g.STROKE
    if abs(x - bold) < 1e-6:
        x = half
    elif abs(x - (width - bold)) < 1e-6:
        x = width - half
    if abs(abs(y) - (g.TOP - bold)) < 1e-6:
        y = math.copysign(g.TOP - half, y)
    if abs(y - (-0.18)) < 1e-6:  # the R's bowl closes exactly on its crossbar
        y = -0.08 - half
    return (x, y)


def _word_shapes(half=g.STROKE):
    """(white letters, K stem, K rays) in world units, positioned as in the 3D word."""
    letters = QPainterPath()
    stem_x = half if half != g.STROKE else g.K_STEM_X
    for i, char in enumerate(g.WORD):
        width = g.WIDTHS[i]
        if char == "K":
            continue
        strokes = g.LETTERS[char][1]
        if half != g.STROKE:
            strokes = [(_snap(a, width, half), _snap(b, width, half)) for a, b in strokes]
        letters.addPath(_shape(strokes, half, width).translated(g.OFFSETS[i], 0.0))
    kx = g.OFFSETS[g.K_INDEX]
    stem = _shape([((stem_x, -0.8), (stem_x, 0.8))], half, g.K_WIDTH).translated(kx, 0.0)
    rays = _k_rays(half, stem_x).translated(kx, 0.0)
    return letters, stem, rays


def _k_rays(half, stem_x):
    join = stem_x + half
    reach = g.K_RAY_X / g.K_RAY_Y
    far = 0.92
    arm = ((join - 0.05, -0.05 / reach), (join + reach * far, far))
    leg = ((join - 0.05, 0.05 / reach), (join + reach * far, -far))
    # The rays stop at the stem's side, so they read as reflecting off its surface.
    keep = QPainterPath()
    keep.addRect(QRectF(join, -g.TOP, g.K_WIDTH + 1.0, 2 * g.TOP))
    return _shape([arm, leg], half, g.K_WIDTH).intersected(keep)


def _world(scale, cx=WIDTH / 2, cy=HEIGHT / 2):
    return QTransform(scale, 0.0, 0.0, -scale, cx, cy)


def _fill(painter, path, colour, transform):
    # Combine with the canvas scale render_logo sets, rather than replacing it.
    painter.save()
    painter.setTransform(transform, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(colour))
    painter.drawPath(path)
    painter.restore()


def _flat(painter):
    """The 3D word pressed flat, all in white."""
    letters, stem, rays = _word_shapes()
    t = _world(WORD_SCALE)
    _fill(painter, letters, INK, t)
    # One outline for the whole K, so no seam shows where the rays meet the stem.
    _fill(painter, stem.united(rays), INK, t)


def _line(painter):
    """A thin, drawn-in-light weight, with the K's rays still the brightest thing."""
    letters, stem, rays = _word_shapes(half=0.03)
    t = _world(WORD_SCALE)
    _fill(painter, letters, INK, t)
    _fill(painter, stem, INK, t)
    _fill(painter, rays, RAY, t)


def _mirror(painter):
    """The word on a horizon line, with its reflection falling away beneath it."""
    letters, stem, rays = _word_shapes()
    scale = WORD_SCALE
    cy = HEIGHT / 2 - 90
    horizon = cy + (g.TOP + 0.03) * scale
    up = _world(scale, cy=cy)
    _fill(painter, letters, INK, up)
    _fill(painter, stem, INK, up)
    _fill(painter, rays, RAY, up)

    down = QTransform(scale, 0.0, 0.0, scale, WIDTH / 2, horizon + (g.TOP + 0.03) * scale)
    layer = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    layer.fill(Qt.GlobalColor.transparent)
    inner = QPainter(layer)
    inner.setRenderHint(QPainter.RenderHint.Antialiasing)
    _fill(inner, letters, INK, down)
    _fill(inner, stem, INK, down)
    _fill(inner, rays, RAY, down)
    fade = QLinearGradient(0, horizon, 0, horizon + 1.0 * scale)
    fade.setColorAt(0.0, QColor(0, 0, 0, 105))
    fade.setColorAt(1.0, QColor(0, 0, 0, 0))
    inner.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    inner.fillRect(0, 0, WIDTH, HEIGHT, QBrush(fade))
    inner.end()
    painter.drawImage(0, 0, layer)

    edge = QPen(QColor(111, 196, 255, 130))
    edge.setWidthF(2.0)
    painter.setPen(edge)
    half_line = g.HALF_WIDTH * scale
    painter.drawLine(QPointF(WIDTH / 2 - half_line, horizon), QPointF(WIDTH / 2 + half_line, horizon))


def _symbol(painter):
    """The K alone as a mark, with the name set small beneath it."""
    scale = 330.0
    cy = HEIGHT / 2 - 90
    cx = WIDTH / 2 - g.K_WIDTH / 2 * scale
    stem = _shape([((g.K_STEM_X, -0.8), (g.K_STEM_X, 0.8))], g.STROKE, g.K_WIDTH)
    t = _world(scale, cx=cx, cy=cy)
    _fill(painter, stem, INK, t)
    _fill(painter, _k_rays(g.STROKE, g.K_STEM_X), RAY, t)

    font = QFont("Bahnschrift", 15)
    font.setPixelSize(74)
    font.setWeight(QFont.Weight.Light)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 13.0)
    painter.setFont(font)
    painter.setPen(INK)
    area = QRectF(0, cy + (g.TOP * scale) + 62, WIDTH, 130)
    painter.drawText(area, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "Reflekt")


DESIGNS = {"flat": _flat, "line": _line, "mirror": _mirror, "symbol": _symbol}


def render_logo(key, height=HEIGHT):
    """Draw one logo to an RGBA8888 image, `height` pixels tall at 16:9."""
    scale = height / HEIGHT
    image = QImage(round(WIDTH * scale), height, QImage.Format.Format_RGBA8888)
    image.fill(STAGE)
    painter = QPainter(image)
    painter.scale(scale, scale)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    DESIGNS[key](painter)
    painter.end()
    return image

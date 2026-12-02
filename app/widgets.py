"""Custom-drawn pieces of the control panel."""

import math

from PyQt6.QtCore import QEasingCurve, QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QBrush, QFontMetricsF, QPainterPath, QLinearGradient, QPainter, QPen, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QAbstractButton, QLayout, QScrollArea, QSizePolicy, QWidget

from . import theme as t
from .render import renderer


def light_pool(painter, centre, radius, alpha, squash=0.3):
    """A soft pool of the warm light lying on the floor."""
    painter.save()
    painter.translate(centre)
    painter.scale(1.0, squash)
    g = QRadialGradient(QPointF(0, 0), radius)
    g.setColorAt(0.0, t.qc(t.LIGHT, alpha))
    g.setColorAt(1.0, t.qc(t.LIGHT, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(g)
    painter.drawEllipse(QPointF(0, 0), radius, radius)
    painter.restore()


def trace_circle(painter, centre, rx, ry, drawn, fade, width):
    """The import circle, lying on the floor. `drawn` (0 to 1) is how much of its
    edge has been traced so far, starting at the back and running round once with
    a point of light at the tip. `fade` (1 to 0) dims the whole thing."""
    if drawn <= 0 or fade <= 0:
        return
    box = QRectF(centre.x() - rx, centre.y() - ry, rx * 2, ry * 2)
    path = QPainterPath()
    path.arcMoveTo(box, 90)
    path.arcTo(box, 90, -360 * min(drawn, 1.0))
    pen = QPen(t.qc(t.LIGHT, int(255 * fade)), width, cap=Qt.PenCapStyle.FlatCap)
    pen.setDashPattern([5, 4])
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(pen)
    painter.drawPath(path)
    if drawn < 1.0:
        tip, glow = path.currentPosition(), width * 9
        g = QRadialGradient(tip, glow)
        g.setColorAt(0.0, t.qc(t.LIGHT, 240))
        g.setColorAt(0.25, t.qc(t.LIGHT, 80))
        g.setColorAt(1.0, t.qc(t.LIGHT, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(g)
        painter.drawEllipse(tip, glow, glow)


class Stage(QWidget):
    """The room from the intro film: a back wall, a mirror floor, and the selected
    model standing on the floor in front of the wall. The window lays the shelf
    and view toggles over it.

    The camera never moves. It sits a little above the floor, looking slightly
    down, so the floor is a band below the line where it meets the wall. The
    model stands far enough forward that all of it, and all of its mirror image,
    is over the floor.
    """

    VIEWS = {"Front": 0.0, "Side": math.pi / 2, "Spin": None}   # angle to hold, or None to keep turning
    ELEVATION = 0.16    # how far the camera looks down, radians
    SETBACK = 1.2       # model units from the wall to the model's centre (models are under 0.95 across)
    FLOOR_GAP = 124     # floor between the wall and the shelf, pixels
    FLOOR_H = 196 + FLOOR_GAP
    MARGIN = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = None
        self.yaw, self.pitch, self.turning = 0.6, self.ELEVATION, True
        self.rise = 1.0   # below 1 while a newly imported model comes up out of the floor
        self.drawn = 1.0  # below 1 while the circle it comes up through is still being traced
        self.setMinimumSize(560, 520)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    def _tick(self):
        if self.turning and self.model and self.isVisible():
            self.yaw += 0.008   # a slow turn, so every side gets seen
            self.update()

    def set_model(self, model):
        self.model = model
        self.update()

    def set_view(self, name):
        angle = self.VIEWS[name]
        self.turning = angle is None
        if not self.turning:
            self.yaw = angle
        self.update()

    def horizon(self):
        """The line where the floor meets the back wall."""
        return self.height() - self.FLOOR_H

    def unit(self):
        """Pixels per model unit."""
        return min((self.horizon() - 80) * 0.4, self.width() * 0.2)

    def foot(self):
        """Where the model stands: on the floor, SETBACK in front of the wall."""
        forward = self.SETBACK * math.sin(self.pitch) * self.unit()
        return QPointF(self.width() * 0.56, self.horizon() + forward)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, hz = self.width(), self.height(), self.horizon()
        foot = self.foot()

        wall = QLinearGradient(0, 0, 0, hz)
        wall.setColorAt(0.0, t.qc(t.WALL_TOP))
        wall.setColorAt(1.0, t.qc(t.WALL_LOW))
        p.fillRect(QRectF(0, 0, w, hz), wall)
        floor = QLinearGradient(0, hz, 0, h)
        floor.setColorAt(0.0, t.qc(t.FLOOR_NEAR))
        floor.setColorAt(1.0, t.qc(t.FLOOR_FAR))
        p.fillRect(QRectF(0, hz, w, h - hz), floor)

        if self.model:
            p.setClipRect(QRectF(0, hz, w, h - hz))
            light_pool(p, foot, w * 0.34, 30, squash=0.2)
            p.setClipRect(QRectF(0, 0, w, hz))
            light_pool(p, QPointF(foot.x(), hz), w * 0.30, 12, squash=0.8)
            p.setClipping(False)
            # Where the model meets the floor, it blocks the light.
            p.save()
            p.translate(foot)
            p.scale(1.0, max(0.08, math.sin(self.pitch)))
            shade = QRadialGradient(QPointF(0, 0), self.unit() * 0.8)
            shade.setColorAt(0.0, t.qc("#000000", int(110 * self.rise)))
            shade.setColorAt(1.0, t.qc("#000000", 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shade)
            p.drawEllipse(QPointF(0, 0), self.unit() * 0.8, self.unit() * 0.8)
            p.restore()
            if self.rise < 1.0:
                light_pool(p, foot, self.unit() * 1.5, int(110 * self.drawn * (1.0 - self.rise ** 3)),
                           squash=math.sin(self.pitch))
                self._import_circle(p)

        # The line where floor meets wall, catching the light behind the model.
        seam = QLinearGradient(0, 0, w, 0)
        reach = 260 / max(w, 1)
        at = foot.x() / max(w, 1)
        seam.setColorAt(0.0, t.qc(t.SEAM_HI))
        seam.setColorAt(max(0.0, at - reach), t.qc(t.SEAM_HI))
        seam.setColorAt(at, t.qc(t.LIGHT, 120) if self.model else t.qc(t.SEAM_HI))
        seam.setColorAt(min(1.0, at + reach), t.qc(t.SEAM_HI))
        seam.setColorAt(1.0, t.qc(t.SEAM_HI))
        p.setPen(QPen(QBrush(seam), 1))
        p.drawLine(QPointF(0, hz + 0.5), QPointF(w, hz + 0.5))

        p.setFont(t.font(17, 700, t.EXPANDED))
        p.setPen(t.qc(t.INK))
        p.drawText(QPointF(self.MARGIN, 43), "REFLEKT")

        if self.model is None:
            p.setFont(t.font(13))
            p.setPen(t.qc(t.STEEL))
            p.drawText(QRectF(0, hz - 60, w, 20), Qt.AlignmentFlag.AlignCenter, "Pick a model from the floor below")
            return

        # The model's name stands at the foot of the wall, like the letters in the film.
        name_font = t.font(34, 600, t.EXPANDED)
        base = hz - 1
        p.setFont(name_font)
        p.setPen(t.qc(t.INK))
        p.drawText(QPointF(self.MARGIN, base), self.model.name)
        p.save()
        p.setClipRect(QRectF(0, hz, w, h - hz))
        p.translate(0, 2 * hz)
        p.scale(1, -1)
        fade = QLinearGradient(0, base, 0, base - 26)
        fade.setColorAt(0.0, t.qc(t.INK, 56))
        fade.setColorAt(1.0, t.qc(t.INK, 0))
        p.setPen(QPen(QBrush(fade), 1))
        p.drawText(QPointF(self.MARGIN, base), self.model.name)
        p.restore()
        p.setFont(t.font(13))
        p.setPen(t.qc(t.STEEL))
        p.drawText(QPointF(self.MARGIN + 2, base - 44), f"{self.model.category}, {self.model.detail}")

        # The model itself, drawn solid into an image just big enough to hold it.
        # The image ends where the shelf begins, and the mirror image fades out by then.
        unit = self.unit()
        left = max(0, int(foot.x() - unit * 1.5))
        top = max(0, int(foot.y() - unit * 2.6))
        wide = min(w - left, int(unit * 3))
        image = renderer().render(self.model, wide, hz + self.FLOOR_GAP - 4 - top,
                                  (foot.x() - left, foot.y() - top), unit, self.yaw, self.pitch, "#E2E5E9",
                                  gain=1.3, reach=unit * 0.9, ratio=self.devicePixelRatioF(), rise=self.rise)
        p.drawImage(QPointF(left, top), image)
        if self.rise < 1.0:
            # The near half of the circle passes in front of the model coming up through it.
            p.setClipRect(QRectF(0, foot.y(), w, h - foot.y()))
            self._import_circle(p)
            p.setClipping(False)

    def _import_circle(self, p):
        """The circle a newly imported model rises through: the same one as on the
        shelf, lying on the floor, lit, and fading as the model clears it."""
        across = self.unit() * 1.02
        trace_circle(p, self.foot(), across, across * math.sin(self.pitch), self.drawn, 1.0 - self.rise ** 3, 1.8)


class ShelfItem(QAbstractButton):
    """One model standing on the floor in the library shelf."""

    GROUND = 98

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{model.name}: {model.category}, {model.detail}")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.hovered = False
        self.pictures = {}   # the model drawn once for each look: resting, hovered, chosen
        self.rise = 1.0      # below 1 while this model comes up out of the import circle
        self.drawn = 1.0     # below 1 while that circle is still being traced

    def sizeHint(self):
        return QSize(128, 180)

    def picture(self, on):
        look = "on" if on else "hover" if self.hovered else "rest"
        key = (look, self.width(), self.devicePixelRatioF())
        if key not in self.pictures or self.rise < 1.0:
            tint, gain = {"on": (t.LIGHT, 1.15), "hover": (t.INK, 1.0), "rest": (t.SILVER, 0.8)}[look]
            image = renderer().render(
                self.model, self.width(), self.GROUND + 44, (self.width() / 2, self.GROUND), 34, 0.6, 0.3,
                tint, gain=gain, reach=30, ratio=key[2], rise=self.rise)
            if self.rise < 1.0:
                return image   # still moving, so not worth keeping
            self.pictures[key] = image
        return self.pictures[key]

    def enterEvent(self, e):
        self.hovered = True
        self.update()

    def leaveEvent(self, e):
        self.hovered = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        on = self.isChecked()
        if on:
            light_pool(p, QPointF(w / 2, self.GROUND), 58, 46)
        if self.rise < 1.0:
            # The import circle it is coming up through, lit, fading as the model clears it.
            left = 1.0 - self.rise ** 3
            light_pool(p, QPointF(w / 2, self.GROUND), 70, int(120 * left * self.drawn))
            trace_circle(p, QPointF(w / 2, self.GROUND), 40, 11, self.drawn, left, 1.4)
        p.drawImage(QPointF(0, 0), self.picture(on))

        f = t.font(13, 600 if on else 400)
        fm = QFontMetricsF(f)
        star = 14 if self.model.favourite else 0
        name = fm.elidedText(self.model.name, Qt.TextElideMode.ElideRight, w - 12 - star)
        tw = fm.horizontalAdvance(name)
        x = (w - tw - star) / 2
        p.setFont(f)
        p.setPen(t.qc(t.INK) if (on or self.hovered) else t.qc(t.STEEL))
        p.drawText(QPointF(x, 158), name)
        if self.model.favourite:
            c = QPointF(x + tw + 9, 153.5)
            pts = [QPointF(c.x() + math.sin(i * math.pi / 5) * (4.6 if i % 2 == 0 else 2.0),
                           c.y() - math.cos(i * math.pi / 5) * (4.6 if i % 2 == 0 else 2.0)) for i in range(10)]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t.qc(t.LIGHT) if on else t.qc(t.STEEL))
            p.drawPolygon(QPolygonF(pts))
        if self.hasFocus():
            p.setPen(QPen(t.qc(t.SILVER), 1))
            p.drawLine(QPointF(x, 165.5), QPointF(x + tw, 165.5))


class Shelf(QScrollArea):
    """Scrolls the shelf sideways; the mouse wheel moves along it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        # Only as wide as the models on it, so Import sits right after the last one.
        return QSize(self.widget().sizeHint().width() if self.widget() else 0, 180)

    def wheelEvent(self, e):
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - (e.angleDelta().y() or e.angleDelta().x()))


class ImportSlot(QAbstractButton):
    """The empty place on the floor where the next model goes. Press it to import one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Add an .stl or .obj file from this computer")
        self.setAccessibleName("Import model")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.hovered = False

    def sizeHint(self):
        return QSize(168, 180)

    def enterEvent(self, e):
        self.hovered = True
        self.update()

    def leaveEvent(self, e):
        self.hovered = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, ground = self.width(), ShelfItem.GROUND
        live = self.hovered or self.hasFocus() or self.isDown()
        line = t.qc(t.INK) if live else t.qc(t.SILVER)

        # A marked-out footprint on the floor, with a plus standing where the model will.
        if live:
            light_pool(p, QPointF(w / 2, ground), 58, 40)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(line if live else t.qc(t.STEEL), 1.2, Qt.PenStyle.DashLine))
        p.drawEllipse(QPointF(w / 2, ground), 40, 11)
        p.setPen(QPen(line, 2, cap=Qt.PenCapStyle.RoundCap))
        mid = QPointF(w / 2, ground - 40)
        p.drawLine(QPointF(mid.x() - 13, mid.y()), QPointF(mid.x() + 13, mid.y()))
        p.drawLine(QPointF(mid.x(), mid.y() - 13), QPointF(mid.x(), mid.y() + 13))

        # The label is a real button outline, so it reads as the thing to press.
        box = QRectF(12, 136, w - 24, 34)
        p.setPen(QPen(line if live else t.qc(t.STEEL), 1.2))
        p.setBrush(t.qc(t.INK, 22) if self.isDown() else t.qc(t.INK, 10))
        p.drawRoundedRect(box, 6, 6)
        p.setFont(t.font(14, 600))
        p.setPen(t.qc(t.INK))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, "Import model…")


class ConeView(QWidget):
    """The tablet seen from above, with the cone's footprint and what is on it now."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = None
        self.yaw = 0.0
        self.flash = 0.0
        self.setMinimumHeight(124)
        self.setMaximumHeight(210)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

    def _tick(self):
        if (self.model or self.flash > 0) and self.isVisible():
            self.yaw += 0.02
            self.flash = max(0.0, self.flash - 0.045)
            self.update()

    def show_model(self, model, flash=False):
        self.model = model
        self.flash = 1.0 if (flash and model) else 0.0
        self.update()

    def cone_centre(self):
        return QPointF(self.rect().center())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        w = min(r.width() - 2, (r.height() - 2) * 1.6)
        body = QRectF(0, 0, w, w / 1.6)
        body.moveCenter(r.center())
        p.setBrush(t.qc("#08090B"))
        p.setPen(QPen(t.qc(t.SEAM_HI), 1.5))
        p.drawRoundedRect(body, 12, 12)
        screen = body.adjusted(8, 8, -8, -8)
        p.setBrush(t.qc("#000000"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(screen, 5, 5)

        radius = screen.height() * 0.44
        centre = screen.center()
        if self.model:
            g = QRadialGradient(centre, radius)
            g.setColorAt(0.0, t.qc(t.LIGHT, int(46 + 110 * self.flash)))
            g.setColorAt(1.0, t.qc(t.LIGHT, int(40 * self.flash)))
            p.setBrush(g)
            p.drawEllipse(centre, radius, radius)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.model:
            p.setPen(QPen(t.qc(t.LIGHT, 150), 1))
        else:
            p.setPen(QPen(t.qc(t.FAINT), 1, Qt.PenStyle.DashLine))
        p.drawEllipse(centre, radius, radius)
        if self.model:
            side = int(radius * 2)
            image = renderer().render(self.model, side, side, (side / 2, side / 2), radius * 0.6, self.yaw, 0.3,
                                      t.LIGHT, gain=1.1, standing=False, ratio=self.devicePixelRatioF())
            p.drawImage(QPointF(centre.x() - side / 2, centre.y() - side / 2), image)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t.qc(t.FAINT))
            p.drawEllipse(centre, 1.5, 1.5)


class Ray(QWidget):
    """The one moving thing: on Send, light runs from the model, along the floor,
    and up to the tablet. Sits over the whole window and ignores the mouse.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.points, self.at, self.arrived = [], 0.0, None
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(720)
        self.anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self._done)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.hide()

    def eventFilter(self, obj, e):
        if obj is self.parent() and e.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
        return False

    def fire(self, points, arrived):
        self.cancel()
        self.points, self.arrived = points, arrived
        self.raise_()
        self.show()
        self.anim.start()

    def finish(self):
        """Skip to the end now."""
        if self.arrived:
            self.anim.stop()
            self._done()

    def cancel(self):
        self.anim.stop()
        self.arrived = None
        self.hide()

    def freeze(self, at):
        """Hold the ray part-way, for screenshots."""
        self.anim.stop()
        self.at = at
        self.update()

    def _step(self, v):
        self.at = v
        self.update()

    def _done(self):
        arrived, self.arrived = self.arrived, None
        self.hide()
        if arrived:
            arrived()

    def paintEvent(self, _):
        if len(self.points) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        legs = list(zip(self.points, self.points[1:]))
        lengths = [math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in legs]
        total = sum(lengths)

        def along(s):
            for (a, b), n in zip(legs, lengths):
                if s <= n or (a, b) == legs[-1]:
                    u = min(s / n, 1.0) if n else 0.0
                    return QPointF(a.x() + (b.x() - a.x()) * u, a.y() + (b.y() - a.y()) * u)
                s -= n

        head = self.at * total
        tail = max(0.0, head - total * 0.42)
        steps = max(2, int((head - tail) / 5))
        prev = along(tail)
        for i in range(1, steps + 1):
            u = i / steps
            here = along(tail + (head - tail) * u)
            p.setPen(QPen(t.qc(t.LIGHT, int(46 * u * u)), 7, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(prev, here)
            p.setPen(QPen(t.qc(t.LIGHT, int(255 * u * u)), 1.6, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(prev, here)
            prev = here
        g = QRadialGradient(prev, 22)
        g.setColorAt(0.0, t.qc(t.LIGHT, 230))
        g.setColorAt(0.25, t.qc(t.LIGHT, 70))
        g.setColorAt(1.0, t.qc(t.LIGHT, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(prev, 22, 22)


class StatusDot(QWidget):
    """Hollow while the tablet is away, lit when it is connected."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lit = False
        self.setFixedSize(12, 12)

    def set_lit(self, lit):
        self.lit = lit
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.lit:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t.qc(t.LIGHT, 70))
            p.drawEllipse(QRectF(0, 0, 12, 12))
            p.setBrush(t.qc(t.LIGHT))
            p.drawEllipse(QRectF(3, 3, 6, 6))
        else:
            p.setPen(QPen(t.qc(t.STEEL), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(2.5, 2.5, 7, 7))


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps, for the category toggles."""

    def __init__(self, parent=None, spacing=4):
        super().__init__(parent)
        self.items = []
        self.gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect, apply):
        x, y, row = rect.x(), rect.y(), 0
        for item in self.items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and row > 0:
                x, y, row = rect.x(), y + row + self.gap, 0
            if apply:
                item.setGeometry(QRect(x, y, hint.width(), hint.height()))
            x += hint.width() + self.gap
            row = max(row, hint.height())
        return y + row - rect.y()

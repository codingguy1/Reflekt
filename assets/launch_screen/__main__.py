"""Live launch-screen gallery.

Run from the assets folder: python -m launch_screen [--style logo_flat] [--seconds N]
Keys: 1-9 switch style, R replay, F fullscreen, Esc quit. Move the mouse and click.
"""

import argparse
import sys
import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QSurfaceFormat
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .renderer import Renderer
from .styles import STYLES

BUTTON_CSS = """
QPushButton {
  background: transparent; border: none; border-bottom: 2px solid transparent;
  color: rgba(255,255,255,120); padding: 6px 14px; font-size: 15px;
}
QPushButton:hover { color: rgba(255,255,255,220); }
QPushButton:focus { outline: none; color: rgba(255,255,255,235); }
QPushButton:checked { color: white; border-bottom: 2px solid white; }
"""


class StageView(QOpenGLWidget):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.renderer = None
        self.style = STYLES[0]()
        self.pointer = (0.0, 0.0)
        self.last = None
        self.aa = 2
        self.res_scale = 1.0
        self.slow_frames = 0
        self.frames_since_change = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(0)

    def initializeGL(self):
        self.renderer = Renderer()
        print("GPU:", self.renderer.gpu_name, flush=True)

    def set_style(self, cls):
        self.style = cls()
        self.last = None

    def replay(self):
        self.set_style(type(self.style))

    def _adapt_quality(self, dt):
        """Lower quality if the GPU can't hold 45 fps. It never climbs back mid-run."""
        self.frames_since_change += 1
        if self.frames_since_change < 20:
            return
        self.slow_frames = self.slow_frames + 1 if dt > 1 / 45 else 0
        if self.slow_frames < 12:
            return
        self.slow_frames = 0
        self.frames_since_change = 0
        if self.aa == 2:
            self.aa = 1
        elif self.res_scale > 0.5:
            self.res_scale = round(self.res_scale - 0.25, 2)
        print(f"Quality lowered: samples={self.aa} scale={self.res_scale}", flush=True)

    def paintGL(self):
        now = time.perf_counter()
        dt = 1 / 60 if self.last is None else min(now - self.last, 0.05)
        raw = 0.0 if self.last is None else now - self.last
        self.last = now
        if raw:
            self._adapt_quality(raw)
        dpr = self.devicePixelRatioF()
        w, h = int(self.width() * dpr), int(self.height() * dpr)
        state = self.style.update(dt, self.pointer, w / max(h, 1))
        rw, rh = max(int(w * self.res_scale), 1), max(int(h * self.res_scale), 1)
        self.renderer.render(rw, rh, state, aa=self.aa)
        self.renderer.blit_to(self.defaultFramebufferObject(), w, h)

    def _to_pointer(self, pos):
        return (
            pos.x() / max(self.width(), 1) * 2 - 1,
            1 - pos.y() / max(self.height(), 1) * 2,
        )

    def mouseMoveEvent(self, event):
        self.pointer = self._to_pointer(event.position())

    def mousePressEvent(self, event):
        self.style.click(*self._to_pointer(event.position()))


class Gallery(QWidget):
    def __init__(self, initial):
        super().__init__()
        self.setWindowTitle("Reflekt launch screens")
        self.resize(1280, 720)
        self.setStyleSheet("background: black;")
        self.stage = StageView()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stage)

        self.bar = QWidget(self)
        self.bar.setStyleSheet("background: transparent;" + BUTTON_CSS)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.buttons = []
        font = QFont("Bahnschrift")
        for index, cls in enumerate(STYLES):
            button = QPushButton(cls.name)
            button.setFont(font)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Press {index + 1}")
            button.clicked.connect(lambda _, i=index: self.choose(i))
            row.addWidget(button)
            self.buttons.append(button)
        self.choose(initial)

    def choose(self, index):
        self.stage.set_style(STYLES[index])
        for i, button in enumerate(self.buttons):
            button.setChecked(i == index)
        self.stage.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.bar.adjustSize()
        self.bar.move((self.width() - self.bar.width()) // 2, self.height() - self.bar.height() - 16)
        self.bar.raise_()

    def keyPressEvent(self, event):
        key = event.key()
        if Qt.Key.Key_1 <= key < Qt.Key.Key_1 + len(STYLES):
            self.choose(key - Qt.Key.Key_1)
        elif key == Qt.Key.Key_R:
            self.stage.replay()
        elif key == Qt.Key.Key_F:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif key == Qt.Key.Key_Escape:
            self.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--style", default=STYLES[0].name)
    parser.add_argument("--seconds", type=float, default=0, help="Close automatically after this long")
    args = parser.parse_args()

    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(sys.argv)
    names = [s.name.lower().replace(" ", "_") for s in STYLES]
    window = Gallery(names.index(args.style.lower().replace(" ", "_")))
    window.show()
    if args.seconds:
        QTimer.singleShot(int(args.seconds * 1000), app.quit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

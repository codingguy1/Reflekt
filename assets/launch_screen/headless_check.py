"""Exercise the real gallery window without ever putting it on screen.

Drives each style through synthetic mouse moves, clicks, keys and a resize, and checks
that frames contain an image. Usage: python -m launch_screen.headless_check
"""

import sys

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QKeyEvent, QMouseEvent, QSurfaceFormat
from PyQt6.QtWidgets import QApplication

from .__main__ import Gallery
from .styles import STYLES


def mouse(widget, kind, x, y):
    point = QPointF(x, y)
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    QApplication.sendEvent(widget, QMouseEvent(kind, point, point, button, buttons, Qt.KeyboardModifier.NoModifier))


def key(widget, code):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, code, Qt.KeyboardModifier.NoModifier))


def brightness(image):
    total = 0
    samples = 0
    for y in range(0, image.height(), 12):
        for x in range(0, image.width(), 12):
            colour = image.pixelColor(x, y)
            total += colour.red() + colour.green() + colour.blue()
            samples += 3
    return total / samples


def main():
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QApplication(sys.argv)

    window = Gallery(0)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    window.show()
    app.processEvents()
    stage = window.stage
    stage.timer.stop()  # frames below are requested explicitly
    failures = []

    def frames(count):
        image = None
        for _ in range(count):
            image = stage.grabFramebuffer()
            app.processEvents()
        return image

    for index, cls in enumerate(STYLES):
        key(window, Qt.Key.Key_1 + index)
        if type(stage.style) is not cls:
            failures.append(f"key {index + 1} did not select {cls.name}")
        before = stage.style
        frames(3)
        before.t = before.duration + 0.1  # jump past the intro
        mouse(stage, QEvent.Type.MouseMove, stage.width() * 0.8, stage.height() * 0.3)
        if stage.pointer == (0.0, 0.0):
            failures.append(f"{cls.name}: mouse move ignored")
        mouse(stage, QEvent.Type.MouseButtonPress, stage.width() * 0.3, stage.height() * 0.45)
        image = frames(20)
        level = brightness(image)
        print(f"{cls.name}: {image.width()}x{image.height()} brightness {level:.1f} pointer {stage.pointer}", flush=True)
        if level < 2:
            failures.append(f"{cls.name}: frame is black")
        key(window, Qt.Key.Key_R)
        if stage.style is before or type(stage.style) is not cls:
            failures.append(f"{cls.name}: replay did not restart")

    window.resize(900, 700)
    app.processEvents()
    image = frames(3)
    if (image.width(), image.height()) != (int(900 * stage.devicePixelRatioF()), int(700 * stage.devicePixelRatioF())):
        failures.append(f"resize gave {image.width()}x{image.height()}")

    print("visible on screen:", window.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen) is False)
    window.close()
    if failures:
        print("FAILED:", *failures, sep="\n  ")
        sys.exit(1)
    print("All checks passed")


if __name__ == "__main__":
    main()

"""Reflekt control panel (laptop side). Layout only, no backend yet.

Run from the repo root: python -m app
Save a screenshot without opening a window: python -m app --screenshot panel.png
"""

import argparse
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from .window import ControlPanel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshot", help="Render the panel hidden and save it to this path")
    parser.add_argument("--send", action="store_true", help="With --screenshot: press Send first")
    parser.add_argument("--ray", type=float, help="With --send: hold the light ray this far along (0 to 1)")
    args = parser.parse_args()

    app = QApplication(sys.argv)
    window = ControlPanel()
    if args.screenshot:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        if args.send:
            window.cards[2].click()
            window.send.click()
            if args.ray is None:
                window.ray.finish()
                window.cards[0].click()
            else:
                window.ray.freeze(args.ray)
        app.processEvents()
        window.grab().save(args.screenshot)
        return
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

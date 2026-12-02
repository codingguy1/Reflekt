"""Colours, type and the Qt stylesheet. Everything is taken from the intro film:
graphite room, silver letters, one warm white light.

LIGHT is reserved for what is live: the selected model, what is on the tablet,
and Send. Ordinary controls use the silvers.
"""

from pathlib import Path

from PyQt6.QtGui import QColor, QFont, QFontDatabase

WALL_TOP = "#14161A"
WALL_LOW = "#23262D"
FLOOR_NEAR = "#1A1C21"
FLOOR_FAR = "#0E1013"
RAIL = "#121418"

INK = "#E6E8EC"
SILVER = "#C9CDD3"
STEEL = "#838993"
FAINT = "#555A63"
SEAM = "#2B2F37"
SEAM_HI = "#3D424C"
LIGHT = "#FFF3DF"

FONT = "Archivo"
EXPANDED = 125  # the wide cut, for the wordmark and the model name on the floor


def load_fonts():
    """Register the bundled typeface. Call once, after QApplication exists."""
    QFontDatabase.addApplicationFont(str(Path(__file__).parent / "fonts" / "Archivo.ttf"))


def font(px, weight=400, width=100, tabular=False):
    f = QFont(FONT)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(weight))
    if width != 100:
        f.setVariableAxis(QFont.Tag("wdth"), width)
        f.setVariableAxis(QFont.Tag("wght"), weight)
    if tabular:
        f.setFeature(QFont.Tag("tnum"), 1)
    return f


def qc(hex_colour, alpha=255):
    c = QColor(hex_colour)
    c.setAlpha(alpha)
    return c


STYLESHEET = f"""
* {{ font-family: "{FONT}"; color: {INK}; font-size: 13px; }}
QToolTip {{ background: {WALL_LOW}; color: {INK}; border: 1px solid {SEAM_HI}; padding: 4px 8px; }}

#rail {{ background: {RAIL}; border-left: 1px solid {SEAM}; }}
#muted {{ color: {STEEL}; }}
#faint {{ color: {FAINT}; font-size: 12px; }}

QLineEdit {{
  background: transparent; border: none; border-bottom: 1px solid {SEAM_HI};
  padding: 6px 0; selection-background-color: {SEAM_HI};
}}
QLineEdit:focus {{ border-bottom-color: {LIGHT}; }}

QPushButton {{
  background: transparent; border: 1px solid {SEAM_HI}; border-radius: 6px; padding: 8px 12px;
}}
QPushButton:hover {{ border-color: {STEEL}; }}
QPushButton:focus {{ border-color: {SILVER}; }}
QPushButton:pressed {{ background: {SEAM}; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {SEAM}; }}

QPushButton#primary {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFF9EE, stop:1 #E9DBC3);
  color: #1B1811; border: 1px solid transparent; font-size: 15px; font-weight: 600; padding: 13px 16px;
}}
QPushButton#primary:hover {{ background: #FFFBF3; }}
QPushButton#primary:focus {{ border-color: {INK}; }}
QPushButton#primary:pressed {{ background: #DCCFB8; }}
QPushButton#primary:disabled {{ background: {WALL_LOW}; color: {FAINT}; }}

QPushButton#toggle {{
  border: none; border-bottom: 1px solid transparent; border-radius: 0;
  padding: 3px 1px; margin-right: 12px; color: {STEEL};
}}
QPushButton#toggle:hover {{ color: {INK}; }}
QPushButton#toggle:focus {{ border-bottom-color: {STEEL}; }}
QPushButton#toggle:checked {{ color: {INK}; border-bottom-color: {LIGHT}; }}

QPushButton#quiet {{ border: none; color: {STEEL}; padding: 4px 0; text-align: left; }}
QPushButton#quiet:hover, QPushButton#quiet:focus {{ color: {INK}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 4px; margin: 0 28px 0 0; }}
QScrollBar::handle:horizontal {{ background: {SEAM}; border-radius: 2px; min-width: 40px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
"""

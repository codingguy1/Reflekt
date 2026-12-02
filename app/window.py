"""The laptop control panel: pick a model, preview it, send it to the tablet.

Layout only. The buttons update what the panel shows and emit signals; nothing
is wired to a tablet yet. The backend should connect to the signals on
ControlPanel (send_requested, clear_requested, intro_requested, import_requested,
calibrate_requested, model_imported).

The panel only chooses what is shown. Size, spin and brightness are set at the cone.
"""

from PyQt6.QtCore import QEasingCurve, QPointF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QVBoxLayout, QWidget,
)

from . import theme as t
from . import models
from .models import CATALOGUE, CATEGORIES
from .widgets import ConeView, FlowLayout, ImportSlot, Ray, Shelf, ShelfItem, Stage, StatusDot

READY = "Pick a model, then send it to the tablet."
TRACE_PART = 0.36   # share of the import animation spent tracing the circle
TRACE = QEasingCurve(QEasingCurve.Type.InOutSine)
RISE = QEasingCurve(QEasingCurve.Type.OutCubic)
FINDER_FROM = 6   # search and categories appear once the library has more models than this


def label(text, name=None):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    return w


def button(text, name=None, tip=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def toggles(names, checked, on_pick, owner):
    """A row of text toggles where one is always chosen."""
    group = QButtonGroup(owner)
    made = []
    for name in names:
        b = button(name, "toggle")
        b.setCheckable(True)
        b.setChecked(name == checked)
        b.clicked.connect(lambda _, n=name: on_pick(n))
        group.addButton(b)
        made.append(b)
    return made


class ControlPanel(QMainWindow):
    send_requested = pyqtSignal(str)        # model id
    clear_requested = pyqtSignal()
    intro_requested = pyqtSignal()
    import_requested = pyqtSignal()
    model_imported = pyqtSignal(str)        # path of the file that was added
    calibrate_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        t.load_fonts()
        self.setWindowTitle("Reflekt")
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)
        self.setStyleSheet(t.STYLESHEET)
        self.selected = None
        self.showing = None
        self.category = "All"

        root = QWidget()
        self.setCentralWidget(root)
        body = QHBoxLayout(root)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        rail = self._rail()  # built first: selecting a model needs the Send button
        body.addWidget(self._stage(), 1)
        body.addWidget(rail, 0)
        self.ray = Ray(root)

        self.cards[0].click()

    # ---- Stage: the model on the floor, and the shelf below it ------------------

    def _stage(self):
        self.view = Stage()
        m = Stage.MARGIN
        lay = QVBoxLayout(self.view)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(m, 22, m - 12, 0)
        top.addStretch(1)
        tips = {"Front": "Hold the model facing you", "Side": "Hold the model side on", "Spin": "Turn the model slowly"}
        for b in toggles(Stage.VIEWS, "Spin", self.view.set_view, self):
            b.setToolTip(tips[b.text()])
            top.addWidget(b)
        lay.addLayout(top)
        lay.addStretch(1)

        floor = QWidget()
        floor.setFixedHeight(Stage.FLOOR_H)
        row = QHBoxLayout(floor)
        row.setContentsMargins(m, Stage.FLOOR_GAP, m, 10)
        row.setSpacing(20)
        self.finder = self._finder()
        row.addWidget(self.finder)
        row.addWidget(self._shelf())
        row.addWidget(self._import_slot())
        row.addStretch(1)
        lay.addWidget(floor)
        return self.view

    def _finder(self):
        """Search and categories. Only worth showing once the library has grown."""
        box = QWidget()
        box.setFixedWidth(196)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search models")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._layout_cards)
        lay.addWidget(self.search)

        cats = QWidget()
        flow = FlowLayout(cats)
        for b in toggles(CATEGORIES, "All", self._set_category, self):
            flow.addWidget(b)
        lay.addWidget(cats)
        lay.addStretch(1)
        box.setVisible(len(CATALOGUE) > FINDER_FROM)
        return box

    def _shelf(self):
        host = QWidget()
        self.shelf_row = QHBoxLayout(host)
        self.shelf_row.setContentsMargins(0, 0, 0, 0)
        self.shelf_row.setSpacing(0)
        self.cards = []
        self.card_group = QButtonGroup(self)
        for model in CATALOGUE:
            self._add_card(model)
        self.empty = label("", "muted")
        self.empty.setFixedWidth(260)
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.empty.setContentsMargins(0, 8, 0, 0)
        self.shelf_row.addWidget(self.empty)
        self.empty.hide()
        self.shelf = Shelf()
        self.shelf.setWidget(host)
        return self.shelf

    def _add_card(self, model):
        card = ShelfItem(model)
        card.clicked.connect(lambda _, mdl=model: self._select(mdl))
        self.card_group.addButton(card)
        self.shelf_row.insertWidget(len(self.cards), card)   # before the "no matches" note
        self.cards.append(card)
        return card

    def _import_slot(self):
        slot = ImportSlot()
        slot.clicked.connect(self.import_requested)
        slot.clicked.connect(self._choose_file)
        self.rising = None   # the shelf item that is coming up, if any
        self.rise_anim = QVariantAnimation(self)
        self.rise_anim.setStartValue(0.0)
        self.rise_anim.setEndValue(1.0)
        self.rise_anim.setDuration(1700)
        self.rise_anim.valueChanged.connect(self._set_import)
        return slot

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import model", "", "3D models (*.stl *.obj)")
        if path:
            self.add_model(path)

    def add_model(self, path):
        """Add a model file to the shelf and bring it up out of the import circle."""
        try:
            model = models.from_path(path)
        except (ValueError, OSError, UnicodeError, IndexError) as problem:
            reason = str(problem) if isinstance(problem, ValueError) else "It may be damaged or not a 3D model."
            self._say(f"Couldn't import that file. {reason}")
            return None
        self._set_import(1.0)   # settle any model that is still coming up
        CATALOGUE.append(model)
        # The new model takes the import circle's place; the circle moves along one.
        card = self._add_card(model)
        self.rising = card
        self._set_import(0.0)
        self.finder.setVisible(len(CATALOGUE) > FINDER_FROM)
        self._layout_cards()
        card.setVisible(True)
        card.click()
        QTimer.singleShot(0, lambda: self.shelf.ensureWidgetVisible(card))
        self.rise_anim.stop()
        self.rise_anim.start()
        self.model_imported.emit(str(path))
        self._say(f"Imported {model.name}.")
        return model

    def _set_import(self, at):
        """Where the import animation is, 0 to 1. First the circle is traced on the
        floor, then the model comes up through it. The shelf and the stage move together.
        """
        if self.rising is None:
            return
        drawn = TRACE.valueForProgress(min(1.0, at / TRACE_PART))
        rise = RISE.valueForProgress(max(0.0, (at - TRACE_PART) / (1.0 - TRACE_PART)))
        if at >= 1.0:
            drawn = rise = 1.0
        self.rising.drawn, self.rising.rise = drawn, rise
        self.rising.update()
        if self.selected is self.rising.model or at >= 1.0:
            self.view.drawn, self.view.rise = drawn, rise
            self.view.update()
        if at >= 1.0:
            self.rising = None

    def _layout_cards(self, _=None):
        query = self.search.text().strip().lower()
        any_shown = False
        for card in self.cards:
            show = (query in card.model.name.lower()
                    and (self.category == "All"
                         or (self.category == "Favourites" and card.model.favourite)
                         or card.model.category == self.category))
            card.setVisible(show)
            any_shown = any_shown or show
        if not any_shown:
            where = "" if self.category == "All" else f" in {self.category}"
            self.empty.setText(
                f"No model named “{self.search.text().strip()}”{where}. Clear the search, or import it."
                if query else f"Nothing in {self.category} yet.")
        self.empty.setVisible(not any_shown)
        self.shelf.updateGeometry()

    def _set_category(self, name):
        self.category = name
        self._layout_cards()

    def _select(self, model):
        self.selected = model
        # Picking another model while one is still coming up shows that one whole.
        mid_import = self.rising and self.rising.model is model
        self.view.drawn, self.view.rise = (self.rising.drawn, self.rising.rise) if mid_import else (1.0, 1.0)
        self.view.set_model(model)
        self.send.setEnabled(model is not self.showing)

    # ---- Rail: the tablet and what is on it ------------------------------------

    def _rail(self):
        box = QFrame()
        box.setObjectName("rail")
        box.setFixedWidth(304)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(22, 20, 22, 14)
        lay.setSpacing(12)

        link = QHBoxLayout()
        link.setSpacing(8)
        self.link_dot = StatusDot()
        self.link_text = label("Tablet not connected", "muted")
        link.addWidget(self.link_dot)
        link.addWidget(self.link_text)
        link.addStretch(1)
        lay.addLayout(link)

        self.tablet_view = ConeView()
        lay.addWidget(self.tablet_view)
        now = QHBoxLayout()
        now.addWidget(label("On the tablet", "muted"))
        now.addStretch(1)
        self.now_showing = label("Nothing")
        now.addWidget(self.now_showing)
        lay.addLayout(now)

        self.send = button("Send to tablet", "primary")
        self.send.clicked.connect(self._send)
        lay.addWidget(self.send)

        row = QHBoxLayout()
        row.setSpacing(8)
        clear = button("Clear tablet", tip="Show nothing on the tablet")
        clear.clicked.connect(self._clear)
        intro = button("Play intro", tip="Show the Reflekt intro on the tablet")
        intro.clicked.connect(self.intro_requested)
        intro.clicked.connect(lambda: self._say("Play intro isn't hooked up yet."))
        row.addWidget(clear)
        row.addWidget(intro)
        lay.addLayout(row)

        self.status = label(READY, "muted")
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.status.setFixedHeight(32)
        lay.addWidget(self.status)

        lay.addStretch(1)
        foot = QHBoxLayout()
        foot.setSpacing(18)
        calibrate = button("Calibrate cone…", "quiet", "Line the image up with the cone on the tablet")
        calibrate.clicked.connect(self.calibrate_requested)
        foot.addWidget(calibrate)
        foot.addWidget(button("Displays", "quiet", "Choose which screen is the tablet"))
        foot.addWidget(button("Settings", "quiet", "App settings"))
        foot.addStretch(1)
        lay.addLayout(foot)
        return box

    def _send(self):
        if self.selected is None:
            return
        model = self.showing = self.selected
        self.send.setEnabled(False)
        self.send_requested.emit(model.id)
        self._say(f"Sending {model.name}…")

        # Light leaves the model, runs along the floor, climbs the seam, and enters the tablet.
        root = self.centralWidget()
        foot = QPointF(self.view.mapTo(root, self.view.foot().toPoint()))
        cone = QPointF(self.tablet_view.mapTo(root, self.tablet_view.cone_centre().toPoint()))
        seam = self.view.mapTo(root, self.view.rect().topRight()).x() + 0.5
        path = [foot, QPointF(seam, foot.y()), QPointF(seam, cone.y()), cone]
        self.ray.fire(path, lambda: self._arrived(model))

    def _arrived(self, model):
        self.tablet_view.show_model(model, flash=True)
        self.now_showing.setText(model.name)
        self._say(f"Sent {model.name}. No tablet is connected yet, so this is only a preview.")

    def _clear(self):
        self.ray.cancel()
        self.showing = None
        self.tablet_view.show_model(None)
        self.now_showing.setText("Nothing")
        self.send.setEnabled(self.selected is not None)
        self.clear_requested.emit()
        self._say("Tablet cleared.")

    def _say(self, text):
        self.status.setText(text)
        QTimer.singleShot(5000, lambda: self.status.text() == text and self.status.setText(READY))

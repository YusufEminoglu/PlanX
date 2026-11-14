# -*- coding: utf-8 -*-
"""PlanX Studio: searchable, persistent and workflow-aware tool launcher."""
from __future__ import annotations

import configparser
import contextlib
import json
import os
import re

from qgis.PyQt.QtCore import QEvent, QObject, QPoint, QSettings, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPalette, QPolygon
from qgis.PyQt.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDockWidget, QHBoxLayout, QLabel,
    QLineEdit, QMenu, QPushButton, QSizePolicy, QStyle, QStyleOptionComboBox,
    QStylePainter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from qgis.core import QgsApplication, QgsRasterLayer, QgsSettings, QgsVectorLayer

from .algorithms.base import DOC_BASE_URL

PLUGIN_DIR = os.path.dirname(__file__)

TOOL_PRESETS = {
    "planx:preparenetwork": {"CREATE_INDEX": True, "MIN_LENGTH": 0.05},
    "planx:networkcentrality": {"RADIUS": 800.0},
    "planx:accessscore": {"THRESHOLD": 15.0},
    "planx:walkability": {"LOW_THRESHOLD": 50.0},
}

GUIDED_WORKFLOWS = {
    "Network → centrality → accessibility → equity": (
        "planx:preparenetwork", "planx:networkcentrality", "planx:accessscore", "planx:accessequity",
    ),
    "Population → housing → capacity → allocation": (
        "planx:populationprojection", "planx:housingneeds", "planx:residentialcapacity", "planx:landallocation",
    ),
    "GTFS → frequency → transit access → equity": (
        "planx:gtfsimport", "planx:transitfrequency", "planx:transitaccess", "planx:accessequity",
    ),
    "Growth → population → access → compare": (
        "planx:growthsim", "planx:popallocate", "planx:accessscore", "planx:scenariocompare",
    ),
    "Hydrology → HAND → flood exposure": (
        "planx:flowaccumulation", "planx:handindex", "planx:floodexposure",
    ),
    "Walkability → cycling → route quality": (
        "planx:walkability", "planx:cyclingstress", "planx:routequality",
    ),
}

#: Tools a newcomer should see first, before any favourites exist.
GETTING_STARTED = ("planx:democity",)

GETTING_STARTED_LABEL = "Getting started"
FAVORITES_LABEL = "★ Favorites"
RECENT_LABEL = "↻ Recent"

# --------------------------------------------------------------------------- #
# Settings: in the active QGIS profile, never the Windows registry.
# --------------------------------------------------------------------------- #
SETTINGS_PREFIX = "planx/studio/"
_LEGACY_ORG, _LEGACY_APP = "PlanX", "UrbanAnalyticsStudio"
_MAX_IDS = 20


def _legacy_settings():
    """The pre-4.23 store (registry on Windows); only ever read from."""
    return QSettings(_LEGACY_ORG, _LEGACY_APP)


def _parse_ids(raw):
    try:
        value = json.loads(str(raw if raw is not None else "[]"))
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)][:_MAX_IDS]


def migrate_legacy_settings(settings=None):
    """Copy favourites/recent from the old store into the profile, once.

    The old values are read, never written or removed: a user who goes back
    to an older PlanX still finds them where that version looks.
    """
    settings = settings or QgsSettings()
    flag = SETTINGS_PREFIX + "legacy_migrated"
    if settings.value(flag, False, type=bool):
        return False
    legacy = _legacy_settings()
    for key in ("favorites", "recent"):
        if settings.contains(SETTINGS_PREFIX + key):
            continue
        ids = _parse_ids(legacy.value(key, "[]"))
        if ids:
            settings.setValue(SETTINGS_PREFIX + key, json.dumps(ids))
    settings.setValue(flag, True)
    return True


def stored_ids(key):
    return _parse_ids(QgsSettings().value(SETTINGS_PREFIX + key, "[]"))


def save_ids(key, values):
    QgsSettings().setValue(SETTINGS_PREFIX + key, json.dumps(list(dict.fromkeys(values))[:_MAX_IDS]))


# --------------------------------------------------------------------------- #
# Plugin version (for the rating link), read from metadata.txt.
# --------------------------------------------------------------------------- #
def plugin_version():
    ini = configparser.ConfigParser()
    try:
        ini.read(os.path.join(PLUGIN_DIR, "metadata.txt"), encoding="utf-8")
        return ini["general"]["version"].strip()
    except (OSError, KeyError, configparser.Error):
        return ""


def rate_url():
    return "https://geophilo.com/feedback/?plugin=planx&v=" + plugin_version()


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #
_SPLIT = re.compile(r"[^0-9a-z]+")


def _words(text):
    return [word for word in _SPLIT.split(str(text).lower()) if word]


def search_words(alg):
    """Words a tool is found by: its name, group and tags, hyphens as spaces."""
    texts = [alg.displayName(), alg.group()]
    try:
        texts.extend(str(tag) for tag in (alg.tags() or []))
    except Exception:  # a broken tags() must not break the panel
        texts = texts[:2]
    words = []
    for text in texts:
        words.extend(_words(text))
    return words


def matches_query(words, query):
    """True when every query word is found among ``words``.

    Short query words (up to four letters: "bus", "bike", "gtfs") must equal a
    whole word, so "bus" does not hit "robustness". Longer ones may start a
    word ("integration" finds "integrations"), or appear in the words run
    together, so "landuse" finds "land use" and "15minute" finds "15 minute".
    """
    terms = _words(query)
    if not terms:
        return True
    vocabulary = set(words)
    compact = "".join(words)
    for term in terms:
        if term in vocabulary:
            continue
        if len(term) <= 4:
            return False
        if any(word.startswith(term) for word in vocabulary):
            continue
        if term in compact:
            continue
        return False
    return True


def first_sentence(text, limit=160):
    """A short tooltip: the first sentence of the help, without markup."""
    plain = re.sub(r"<[^>]+>", " ", str(text or ""))
    plain = re.sub(r"\s+", " ", plain).strip()
    if not plain:
        return ""
    match = re.search(r"(?<=[.!?])\s", plain)
    sentence = plain[:match.start()] if match else plain
    if len(sentence) > limit:
        sentence = sentence[:limit - 1].rsplit(" ", 1)[0] + "…"
    return sentence


# --------------------------------------------------------------------------- #
# "Only tools for the active layer"
# --------------------------------------------------------------------------- #
#: QgsProcessing.SourceType values, as plain ints on Qt5 and Qt6 alike.
_MAP_LAYER, _ANY_GEOMETRY, _POINT, _LINE, _POLYGON, _RASTER, _TABLE = -2, -1, 0, 1, 2, 3, 5
#: Qgis.GeometryType / QgsWkbTypes.GeometryType: no geometry at all.
_NULL_GEOMETRY = 4


def _as_int(value):
    return int(getattr(value, "value", value))


def _vector_fits(wanted, layer):
    """True when a vector ``layer`` has a geometry type in ``wanted``
    (a set of SourceType ints)."""
    if not wanted or _MAP_LAYER in wanted or (_ANY_GEOMETRY in wanted and _TABLE in wanted):
        return True
    geometry = _as_int(layer.geometryType())
    if geometry == _NULL_GEOMETRY:
        return _TABLE in wanted
    if geometry in (_POINT, _LINE, _POLYGON):
        return bool(wanted & {_ANY_GEOMETRY, _TABLE, geometry})
    return bool(wanted & {_ANY_GEOMETRY, _TABLE})


def source_accepts_layer(parameter, layer):
    """True when a vector-source parameter can take ``layer``.

    ``checkValueIsAcceptable`` only asks whether the value *is* a vector
    layer: a point layer passes for a parameter that wants lines, so the
    filter used to hide nothing. The parameter's geometry types decide.
    """
    if not parameter.checkValueIsAcceptable(layer):
        return False
    if not isinstance(layer, QgsVectorLayer):
        return True
    return _vector_fits({_as_int(item) for item in parameter.dataTypes()}, layer)


def _input_accepts_layer(parameter, layer):
    """True when a layer input of any kind (vector source, raster, list of
    layers) can take ``layer``."""
    kind = parameter.type()
    if kind == "raster":
        return isinstance(layer, QgsRasterLayer)
    if kind == "multilayer":
        wanted = _as_int(parameter.layerType())
        if wanted == _MAP_LAYER:
            return True
        if wanted == _RASTER:
            return isinstance(layer, QgsRasterLayer)
        return isinstance(layer, QgsVectorLayer) and _vector_fits({wanted}, layer)
    return source_accepts_layer(parameter, layer)


def _is_layer_input(parameter):
    return hasattr(parameter, "dataTypes") or parameter.type() in ("raster", "multilayer")


def tool_fits_layer(alg, layer):
    """True when one of the tool's layer inputs can take ``layer`` (or the
    tool has none, or no layer is active).

    Raster inputs and lists of layers count too: with a DEM active the
    viewshed and walking-slope tools stay listed, and with a point layer
    active the raster-only tools (sun hours, sky view factor) drop out.
    """
    if layer is None:
        return True
    inputs = [item for item in alg.parameterDefinitions() if _is_layer_input(item)]
    if not inputs:
        return True
    return any(_input_accepts_layer(parameter, layer) for parameter in inputs)


# --------------------------------------------------------------------------- #
# Theme: one light and one dark palette, both >= 4.5:1 for every text.
# --------------------------------------------------------------------------- #
LIGHT = {
    "bg": "#f4f7fb", "surface": "#ffffff", "text": "#111827", "muted": "#374151",
    "border": "#94a3b8", "button": "#e2e8f0", "button_hover": "#cbd5e1",
    "accent": "#0f6b6b", "accent_hover": "#0b5555", "on_accent": "#ffffff",
    "gold": "#cf9836", "gold_hover": "#b8862d", "on_gold": "#111827",
    "selection": "#d9f3f2", "on_selection": "#0b4f4f", "placeholder": "#4b5563",
    "header_end": "#0b5555",
    "good": "#1d6b3f", "warn": "#8a5300", "bad": "#b42318", "info": "#0f6b6b",
}
DARK = {
    "bg": "#2b2b2b", "surface": "#1f1f1f", "text": "#f3f4f6", "muted": "#d1d5db",
    "border": "#6b7280", "button": "#3f3f46", "button_hover": "#52525b",
    "accent": "#0f6b6b", "accent_hover": "#138080", "on_accent": "#ffffff",
    "gold": "#cf9836", "gold_hover": "#e0ab4a", "on_gold": "#111827",
    "selection": "#0f5c5c", "on_selection": "#ffffff", "placeholder": "#b4b4bb",
    "header_end": "#0b5555",
    "good": "#4ade80", "warn": "#fbbf24", "bad": "#fca5a5", "info": "#5eead4",
}


def is_dark_theme():
    app = QApplication.instance()
    if app is None:
        return False
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def theme_tokens():
    return DARK if is_dark_theme() else LIGHT


def dock_qss(t, body_name):
    """Stylesheet for a PlanX dock body (set on the body, so it beats the theme).

    Check boxes get a colour only: any background or border on them blanks the
    indicator on Qt6 (TRAPS 3.7).
    """
    return f"""
QWidget#{body_name} {{ background: {t['bg']}; }}
QLabel {{ color: {t['text']}; background: transparent; }}
QLabel#planxHeader {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent']},stop:1 {t['header_end']});
 color: {t['on_accent']}; font-weight: bold; font-size: 13px; padding: 8px 10px; border-radius: 6px; }}
QLabel#planxHint {{ color: {t['muted']}; }}
QCheckBox {{ color: {t['text']}; }}
QTreeWidget {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; font-size: 12px; }}
QTreeWidget::item {{ color: {t['text']}; background: transparent; }}
QTreeWidget::item:hover {{ color: {t['text']}; background: {t['button']}; }}
QTreeWidget::item:selected {{ background: {t['selection']}; color: {t['on_selection']}; }}
QLineEdit, QComboBox {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
 border-radius: 4px; padding: 4px; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{ background: {t['surface']}; color: {t['text']};
 selection-background-color: {t['selection']}; selection-color: {t['on_selection']}; }}
QPushButton {{ background: {t['button']}; color: {t['text']}; border: 1px solid {t['border']};
 border-radius: 4px; padding: 5px 8px; }}
QPushButton:hover {{ background: {t['button_hover']}; }}
QPushButton#planxAccent {{ background: {t['accent']}; color: {t['on_accent']}; border: 1px solid {t['accent']};
 font-weight: bold; }}
QPushButton#planxAccent:hover {{ background: {t['accent_hover']}; }}
QPushButton#planxRate {{ background: {t['gold']}; color: {t['on_gold']}; border: 1px solid {t['gold']}; font-weight: bold; }}
QPushButton#planxRate:hover {{ background: {t['gold_hover']}; }}
QScrollArea, QScrollArea > QWidget > QWidget#planxCards {{ background: transparent; border: none; }}
QFrame#planxCard {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 8px; }}
QFrame#planxCard QLabel {{ border: none; }}
QLabel#planxCardLabel {{ color: {t['muted']}; font-size: 10px; font-weight: bold; }}
QLabel#planxCardSub {{ color: {t['muted']}; font-size: 10px; }}
"""


class _PlaceholderKeeper(QObject):
    """Keeps a line edit's placeholder colour through style sheet re-polishes.

    A style sheet ``color`` makes Qt draw the placeholder at half the text
    alpha (about 3.4:1), and every polish re-derives it, so a palette set
    once before the widget is shown is lost. Re-applying it after each
    polish or style change is what survives on Qt 5.15 and Qt 6.
    """

    _EVENTS = (QEvent.Type.Polish, QEvent.Type.StyleChange, QEvent.Type.Show)

    def __init__(self, edit, colour):
        super().__init__(edit)
        self.colour = QColor(colour)
        edit.installEventFilter(self)
        self.apply(edit)

    def apply(self, edit):
        try:
            palette = edit.palette()
        except RuntimeError:  # the edit is gone
            return
        role = QPalette.ColorRole.PlaceholderText
        groups = (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive)
        if all(palette.color(group, role) == self.colour for group in groups):
            return
        for group in groups:
            palette.setColor(group, role, self.colour)
        edit.setPalette(palette)

    def eventFilter(self, obj, event):  # noqa: N802 - Qt override
        if event.type() in self._EVENTS:
            QTimer.singleShot(0, lambda: self.apply(obj))
        return False


def set_placeholder_colour(edit, colour):
    """Pin a line edit's placeholder colour (see ``_PlaceholderKeeper``)."""
    keeper = getattr(edit, "_planx_placeholder", None)
    if keeper is None:
        edit._planx_placeholder = _PlaceholderKeeper(edit, colour)
    else:
        keeper.colour = QColor(colour)
        keeper.apply(edit)


class ElidingComboBox(QComboBox):
    """A combo that may be narrower than its longest entry: the text elides."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.currentTextChanged.connect(self.setToolTip)

    def elided_text(self):
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, self)
        return self.fontMetrics().elidedText(self.currentText(), Qt.TextElideMode.ElideRight, max(rect.width() - 4, 8))

    def paintEvent(self, _event):  # noqa: N802 - Qt override
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        option.currentText = self.elided_text()
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)
        # The dock style sheet hides the style's arrow (a styled border leaves
        # Qt drawing it as a stray bar, or not at all), so draw a plain one
        # in the text colour: same look under every theme and runtime.
        arrow = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxArrow, self)
        centre_x, centre_y, half = arrow.center().x(), arrow.center().y() + 1, 4
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().color(QPalette.ColorRole.Text))
        painter.drawPolygon(QPolygon([QPoint(centre_x - half, centre_y - 2), QPoint(centre_x + half, centre_y - 2),
                                      QPoint(centre_x, centre_y + 3)]))


class PlanXStudioDock(QDockWidget):
    def __init__(self, iface, open_dashboard=None):
        super().__init__("PlanX Studio")
        self.iface = iface
        self._open_dashboard = open_dashboard
        self.setObjectName("PlanXStudioDock")
        migrate_legacy_settings()
        body = QWidget()
        body.setObjectName("planxDockBody")
        self.body = body
        layout = QVBoxLayout(body)
        layout.setContentsMargins(8, 8, 8, 8)
        header = QLabel("PlanX - Urban Analytics Studio")
        header.setObjectName("planxHeader")
        header.setWordWrap(True)
        layout.addWidget(header)
        hint = QLabel("New here? Start with Generate Demo City. Double-click a tool to run it; right-click for more.")
        hint.setObjectName("planxHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search planning tools…")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Matches tool names, groups and keywords, e.g. bus, earthquake, 15 minute.")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)

        flow = QHBoxLayout()
        self.workflow_combo = ElidingComboBox()
        self.workflow_combo.addItems(GUIDED_WORKFLOWS)
        flow.addWidget(self.workflow_combo, 1)
        run = QPushButton("Run")
        run.setToolTip("Open each step of the chosen workflow in turn.")
        run.clicked.connect(self._launch_workflow)
        flow.addWidget(run)
        layout.addLayout(flow)

        self.compatible_only = QCheckBox("Only tools for the active layer")
        self.compatible_only.setToolTip("Hide tools whose inputs cannot take the active layer.")
        self.compatible_only.toggled.connect(self._populate)
        layout.addWidget(self.compatible_only)

        button_row = QHBoxLayout()
        docs = QPushButton("Manual")
        docs.setObjectName("planxAccent")
        docs.setToolTip("Open the PlanX manual in the browser.")
        docs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(DOC_BASE_URL)))
        button_row.addWidget(docs)
        self.dashboard_button = QPushButton("Dashboard")
        self.dashboard_button.setToolTip("Open the PlanX Dashboard: score cards and the HTML report.")
        self.dashboard_button.clicked.connect(self._dashboard)
        self.dashboard_button.setVisible(open_dashboard is not None)
        button_row.addWidget(self.dashboard_button)
        rate_btn = QPushButton("★ Rate")
        rate_btn.setObjectName("planxRate")
        rate_btn.setToolTip("Rate PlanX and leave feedback on GeoPhilo.")
        rate_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(rate_url())))
        button_row.addWidget(rate_btn)
        layout.addLayout(button_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemDoubleClicked.connect(self._launch)
        layout.addWidget(self.tree, 1)
        self.apply_theme()
        self.setWidget(body)
        self._populate()
        self._layer_signal = None
        self._connect_active_layer()

    # "Only tools for the active layer" has to follow the active layer: the
    # list was filtered once, when the box was ticked, and then kept showing
    # the tools for whichever layer had been active at that moment.
    def _connect_active_layer(self):
        signal = getattr(self.iface, "currentLayerChanged", None)
        if signal is None or self._layer_signal is not None:
            return
        with contextlib.suppress(TypeError, RuntimeError, AttributeError):
            signal.connect(self._on_active_layer_changed)
            self._layer_signal = signal

    def _on_active_layer_changed(self, *_args):
        if self.compatible_only.isChecked():
            self._populate()

    def teardown(self):
        """Stop following the active layer; called on plugin unload."""
        signal, self._layer_signal = self._layer_signal, None
        if signal is not None:
            with contextlib.suppress(TypeError, RuntimeError):
                signal.disconnect(self._on_active_layer_changed)

    def apply_theme(self):
        self._dark = is_dark_theme()
        tokens = DARK if self._dark else LIGHT
        self.body.setStyleSheet(dock_qss(tokens, "planxDockBody"))
        set_placeholder_colour(self.search, tokens["placeholder"])

    def changeEvent(self, event):  # noqa: N802 - Qt override
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) \
                and getattr(self, "_dark", None) is not None and is_dark_theme() != self._dark:
            self.apply_theme()

    def _dashboard(self):
        if self._open_dashboard is not None:
            self._open_dashboard()

    # Kept as methods for callers of 4.22 and earlier.
    @staticmethod
    def _stored_ids(key):
        return stored_ids(key)

    @staticmethod
    def _save_ids(key, values):
        save_ids(key, values)

    def _populate(self):
        self.tree.clear()
        provider = QgsApplication.processingRegistry().providerById("planx")
        if provider is None:
            self.tree.addTopLevelItem(QTreeWidgetItem(["PlanX provider not loaded"]))
            return
        fallback = QIcon(os.path.join(PLUGIN_DIR, "icons", "icon.png"))
        # Read the count off the provider rather than keeping a literal here: the
        # number is in the manual, the README and metadata.txt already, and a
        # fourth copy nobody checks is a fourth copy that goes stale. A late
        # release shipped this reading "Search 71 planning tools" against 72.
        self.search.setPlaceholderText(
            f"Search {len(provider.algorithms())} planning tools…")
        self._shortcut_group(provider, GETTING_STARTED_LABEL, list(GETTING_STARTED), fallback)
        self._shortcut_group(provider, FAVORITES_LABEL, stored_ids("favorites"), fallback)
        self._shortcut_group(provider, RECENT_LABEL, stored_ids("recent"), fallback)
        groups = {}
        for alg in provider.algorithms():
            if self.compatible_only.isChecked() and not self._compatible(alg):
                continue
            groups.setdefault(alg.group(), []).append(alg)
        for group in sorted(groups):
            parent = QTreeWidgetItem([group])
            self.tree.addTopLevelItem(parent)
            for alg in sorted(groups[group], key=lambda item: item.displayName()):
                self._add_algorithm_item(parent, alg, fallback)
            parent.setExpanded(True)
        self._filter(self.search.text())

    @staticmethod
    def _add_algorithm_item(parent, alg, fallback):
        item = QTreeWidgetItem([alg.displayName()])
        icon = alg.icon()
        item.setIcon(0, icon if not icon.isNull() else fallback)
        tip = first_sentence(alg.shortHelpString())
        if alg.id() in GETTING_STARTED:
            tip = "Start here: " + (tip or alg.displayName())
        item.setToolTip(0, tip + "\nRight-click → View Documentation for the full help." if tip else "")
        item.setData(0, Qt.ItemDataRole.UserRole, alg.id())
        item.setData(0, Qt.ItemDataRole.UserRole + 1, " ".join(search_words(alg)))
        parent.addChild(item)

    def _shortcut_group(self, provider, label, identifiers, fallback):
        algorithms = [provider.algorithm(item.split(":", 1)[-1]) for item in identifiers]
        algorithms = [item for item in algorithms if item is not None]
        if not algorithms:
            return
        parent = QTreeWidgetItem([label])
        self.tree.addTopLevelItem(parent)
        for alg in algorithms:
            self._add_algorithm_item(parent, alg, fallback)
        parent.setExpanded(True)

    def _compatible(self, alg):
        return tool_fits_layer(alg, self.iface.activeLayer())

    def _launch(self, item, _column):
        alg_id = item.data(0, Qt.ItemDataRole.UserRole)
        if not alg_id:
            return
        try:
            import processing
            save_ids("recent", [alg_id] + stored_ids("recent"))
            processing.execAlgorithmDialog(alg_id, dict(TOOL_PRESETS.get(alg_id, {})))
            self._populate()
        except Exception as exc:
            self.iface.messageBar().pushWarning("PlanX", f"Could not open tool: {exc}")

    def _context_menu(self, pos):
        item = self.tree.itemAt(pos)
        alg_id = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not alg_id:
            return
        menu = QMenu(self)
        favorites = stored_ids("favorites")
        action = menu.addAction("Remove from Favorites" if alg_id in favorites else "Add to Favorites")
        action.triggered.connect(lambda: self._toggle_favorite(alg_id))
        if alg_id in TOOL_PRESETS:
            preset = menu.addAction("Launch with Recommended Preset")
            preset.triggered.connect(lambda: self._launch_preset(alg_id))
        help_action = menu.addAction("View Documentation")
        help_action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(DOC_BASE_URL + "#" + alg_id.split(":")[-1])))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _toggle_favorite(self, alg_id):
        favorites = stored_ids("favorites")
        favorites.remove(alg_id) if alg_id in favorites else favorites.insert(0, alg_id)
        save_ids("favorites", favorites)
        self._populate()

    @staticmethod
    def _launch_preset(alg_id):
        import processing
        processing.execAlgorithmDialog(alg_id, dict(TOOL_PRESETS.get(alg_id, {})))

    def _launch_workflow(self):
        workflow = self.workflow_combo.currentText()
        steps = GUIDED_WORKFLOWS.get(workflow, ())
        registry = QgsApplication.processingRegistry()
        try:
            import processing
            for index, alg_id in enumerate(steps):
                alg = registry.algorithmById(alg_id)
                name = alg.displayName() if alg is not None else alg_id
                self.iface.messageBar().pushInfo(
                    "PlanX", f"{workflow} - step {index + 1} of {len(steps)}: {name}")
                if processing.execAlgorithmDialog(alg_id, dict(TOOL_PRESETS.get(alg_id, {}))) is None:
                    break
        except Exception as exc:  # a broken step must not leave an exception in a Qt slot
            self.iface.messageBar().pushWarning("PlanX", f"Could not open the workflow step: {exc}")

    def _filter(self, text):
        query = text.strip()
        for index in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(index)
            visible = False
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                words = str(child.data(0, Qt.ItemDataRole.UserRole + 1) or child.text(0)).split()
                matched = matches_query(words, query)
                child.setHidden(not matched)
                visible = visible or matched
            parent.setHidden(not visible)
            if query:
                parent.setExpanded(True)

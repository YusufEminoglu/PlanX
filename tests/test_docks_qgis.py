"""Offscreen QGIS checks for the PlanX docks (Studio and Dashboard).

Run on both runtimes, each with a fresh profile::

    set QGIS_CUSTOM_CONFIG_PATH=<new empty folder>
    python-qgis-ltr.bat -m planx.tests.test_docks_qgis

Covers: the Dashboard is reachable from the plugin and leaves nothing behind
on close/unload; the Studio search finds tools by name, group, tags and
hyphen/space variants, whole words for short queries; every dock text and
button is at least 4.5:1 under the default, Night Mapping and Blend of Gray
themes (measured on rendered pixels); favourites/recent live in the QGIS
profile and the old registry values are migrated once, read-only; both docks
fit a 1366x728 screen; tooltips are short; the rating link carries the
running version; Generate Demo City is in a Getting started entry.

No network: URL opening is recorded, never performed, and any request to a
non-local host fails the run. The exit code is the number of failed checks.
"""
from __future__ import annotations

import configparser
import os
import shutil
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
# Always a profile of this run's own. A runner may hand every suite and both
# runtimes one QGIS_CUSTOM_CONFIG_PATH (pf verify does); the settings check
# would then read favourites and the "migrated" flag that an earlier run
# wrote. A unique folder inside the given root stays in the runner's sandbox
# and is never shared, including between parallel runs.
_ROOT = os.environ.get("QGIS_CUSTOM_CONFIG_PATH") or None
if _ROOT:
    os.makedirs(_ROOT, exist_ok=True)
PROFILE = tempfile.mkdtemp(prefix="planx-docks-cfg-", dir=_ROOT)
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = PROFILE

ERRORS = []  # exceptions raised inside Qt slots


def _excepthook(kind, value, tb):
    ERRORS.append("".join(traceback.format_exception(kind, value, tb)))


sys.excepthook = _excepthook

from qgis.core import QgsApplication  # noqa: E402

THEMES = ("default", "Night Mapping", "Blend of Gray")
MIN_RATIO = 4.5
DOCK_WIDTH = 340
SCREEN = (1366, 728)
OPENED = []
REFUSED = []
RESULTS = []
PROVIDERS = []


def check(name):
    def wrap(func):
        def run():
            before = len(ERRORS)
            try:
                func()
                if len(ERRORS) > before:
                    raise AssertionError("exception inside a Qt slot:\n" + "\n".join(ERRORS[before:]))
                RESULTS.append((name, True, ""))
                print(f"PASS {name}", flush=True)
            except BaseException as exc:  # report and continue with the next check
                detail = f"{type(exc).__name__}: {exc}"
                RESULTS.append((name, False, detail))
                print(f"FAIL {name}: {detail}", flush=True)
                traceback.print_exc()
        run.__name__ = func.__name__
        return run
    return wrap


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _flush():
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    for _ in range(3):
        QgsApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _metadata_version():
    ini = configparser.ConfigParser()
    ini.read(os.path.join(_planx_dir(), "metadata.txt"), encoding="utf-8")
    return ini["general"]["version"].strip()


def _planx_dir():
    import planx
    return os.path.dirname(os.path.abspath(planx.__file__))


class FakeIface:
    """Just enough of QgisInterface for the plugin shell, on a real QMainWindow."""

    def __init__(self):
        from unittest.mock import MagicMock
        from qgis.PyQt.QtWidgets import QMainWindow, QWidget
        self.window = QMainWindow()
        self.window.setCentralWidget(QWidget())
        self.window.resize(*SCREEN)
        self.menu = {}
        self.toolbar = []
        self.bar = MagicMock()

    def mainWindow(self):  # noqa: N802 - QGIS API
        return self.window

    def addToolBarIcon(self, action):  # noqa: N802
        self.toolbar.append(action)

    def removeToolBarIcon(self, action):  # noqa: N802
        if action in self.toolbar:
            self.toolbar.remove(action)

    def addPluginToMenu(self, menu, action):  # noqa: N802
        self.menu.setdefault(menu, []).append(action)

    def removePluginMenu(self, menu, action):  # noqa: N802
        if action in self.menu.get(menu, []):
            self.menu[menu].remove(action)

    def addDockWidget(self, area, dock):  # noqa: N802
        self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock):  # noqa: N802
        self.window.removeDockWidget(dock)

    def messageBar(self):  # noqa: N802
        return self.bar

    @staticmethod
    def activeLayer():  # noqa: N802
        return None


def _layer(name, fields, values, geometry="Point"):
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer
    uri = f"{geometry}?crs=EPSG:32635" + "".join(f"&field={f}:double" for f in fields)
    layer = QgsVectorLayer(uri, name, "memory")
    features = []
    for index, row in enumerate(values):
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(500000 + index * 10, 4500000)))
        feature.setAttributes(list(row))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    return layer


def _studio(iface):
    from planx.studio_dock import PlanXStudioDock
    try:
        return PlanXStudioDock(iface, open_dashboard=lambda: None)
    except TypeError:  # 4.22 and earlier take no callback
        return PlanXStudioDock(iface)


def _lum(colour):
    def channel(value):
        value /= 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green()) + 0.0722 * channel(colour.blue())


def _ratio(image, rect):
    """Contrast of the strongest colour against the dominant one in ``rect``."""
    from collections import Counter
    from qgis.PyQt.QtGui import QColor
    rect = rect.intersected(image.rect())
    counts = Counter()
    for y in range(rect.top(), rect.bottom() + 1):
        for x in range(rect.left(), rect.right() + 1):
            counts[image.pixel(x, y)] += 1
    if not counts:
        return None
    background = QColor(counts.most_common(1)[0][0])
    lb = _lum(background)
    best = 1.0
    for pixel, count in counts.items():
        if count < 3:
            continue
        lp = _lum(QColor(pixel))
        best = max(best, (max(lb, lp) + 0.05) / (min(lb, lp) + 0.05))
    return round(best, 2)


def _text_regions(dock):
    """(description, rect in dock coordinates) for every visible text."""
    from qgis.PyQt.QtCore import QPoint, QRect
    from qgis.PyQt.QtWidgets import (QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton,
                                     QStyle, QStyleOptionComboBox, QTreeWidget)
    body = dock.widget()
    regions = []

    def add(widget, label, rect):
        origin = widget.mapTo(dock, QPoint(0, 0))
        regions.append((f"{type(widget).__name__} '{label[:40]}'", rect.translated(origin)))

    for widget in body.findChildren(QLabel):
        if widget.isVisible() and widget.width() > 4 and widget.text().strip():
            add(widget, widget.text(), widget.rect())
    for widget in body.findChildren(QPushButton):
        if widget.isVisible():
            add(widget, widget.text(), widget.rect().adjusted(3, 3, -3, -3))
    for widget in body.findChildren(QCheckBox):
        if widget.isVisible():
            add(widget, widget.text(), widget.rect().adjusted(22, 0, 0, 0))
    for widget in body.findChildren(QLineEdit):
        if widget.isVisible() and not isinstance(widget.parent(), QComboBox):
            label = widget.text() or "(placeholder) " + widget.placeholderText()
            add(widget, label, widget.rect().adjusted(3, 3, -24, -3))
    for widget in body.findChildren(QComboBox):
        if widget.isVisible():
            option = QStyleOptionComboBox()
            widget.initStyleOption(option)
            field = widget.style().subControlRect(
                QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, widget)
            add(widget, widget.currentText(), field)
    for tree in body.findChildren(QTreeWidget):
        offset = tree.viewport().mapTo(dock, QPoint(0, 0))
        rows = []
        for index in range(min(tree.topLevelItemCount(), 4)):
            parent = tree.topLevelItem(index)
            if parent.isHidden():
                continue
            rows.append(parent)
            rows.extend(parent.child(j) for j in range(min(parent.childCount(), 2)))
        for item in rows:
            rect = tree.visualItemRect(item)
            if rect.height() <= 0:
                continue
            if not item.icon(0).isNull():
                rect = QRect(rect.left() + tree.iconSize().width() + 22, rect.top(),
                             rect.width() - tree.iconSize().width() - 22, rect.height())
            regions.append((f"tree '{item.text(0)[:40]}'", rect.translated(offset)))
    return regions


# --------------------------------------------------------------------------- #
# checks
# --------------------------------------------------------------------------- #
@check("settings live in the QGIS profile; registry values migrated once, read-only")
def check_settings():
    from qgis.core import QgsSettings
    with open(LEGACY_INI, "rb") as handle:
        legacy_before = handle.read()
    settings = QgsSettings()
    path = os.path.normcase(os.path.abspath(settings.fileName()))
    if not path.startswith(os.path.normcase(os.path.abspath(PROFILE))):
        raise AssertionError(f"QgsSettings is not in the test profile: {path}")
    iface = FakeIface()
    dock = _studio(iface)
    stored = str(QgsSettings().value("planx/studio/favorites", ""))
    if "planx:democity" not in stored:
        raise AssertionError(f"legacy favourites not migrated into the profile (got {stored!r})")
    if "planx:spacesyntax" not in str(QgsSettings().value("planx/studio/recent", "")):
        raise AssertionError("legacy recent tools not migrated into the profile")
    dock._toggle_favorite("planx:networkcentrality")
    if "planx:networkcentrality" not in str(QgsSettings().value("planx/studio/favorites", "")):
        raise AssertionError("a new favourite was not written to the profile")
    QgsSettings().sync()
    with open(LEGACY_INI, "rb") as handle:
        if handle.read() != legacy_before:
            raise AssertionError("the legacy store was modified")
    # Migration is one-off: a second dock must not pull the old list back in.
    dock._toggle_favorite("planx:democity")
    _studio(iface).deleteLater()
    if "planx:democity" in str(QgsSettings().value("planx/studio/favorites", "")):
        raise AssertionError("legacy favourites migrated a second time")
    dock.deleteLater()
    iface.window.deleteLater()
    _flush()


@check("search: name, group, tags, hyphen/space variants, whole words for short queries")
def check_search():
    iface = FakeIface()
    dock = _studio(iface)

    def visible(term):
        dock.search.setText(term)
        names = set()
        for i in range(dock.tree.topLevelItemCount()):
            parent = dock.tree.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                if not child.isHidden() and not parent.isHidden():
                    names.add(child.text(0))
        return names

    expectations = {
        "betweenness": lambda hits: "Network Centrality" in hits,
        "integration": lambda hits: "Space Syntax (Segment Angular Analysis)" in hits,
        "earthquake": lambda hits: any(n.startswith(("Seismic", "Ground Motion", "Liquefaction")) for n in hits),
        "15 minute": lambda hits: "Multi-Amenity Access Score (15-Minute City)" in hits,
        "15-minute": lambda hits: "Multi-Amenity Access Score (15-Minute City)" in hits,
        "bike": lambda hits: "Cycling Stress (LTS)" in hits,
        "bus": lambda hits: bool(hits) and not any("Robustness" in n for n in hits),
        "land use": lambda hits: "Land-Use Balance (Per-Capita Standards)" in hits,
        "space syntax": lambda hits: "Space Syntax (Segment Angular Analysis)" in hits,
    }
    failures = []
    for term, ok in expectations.items():
        hits = visible(term)
        if not ok(hits):
            failures.append(f"{term!r} -> {sorted(hits)[:6]}")
    dock.search.setText("")

    # The matcher on its own, with tags it cannot have learnt from the catalogue.
    try:
        from planx.studio_dock import matches_query, search_words
    except ImportError as exc:
        raise AssertionError("; ".join(failures + [f"matcher missing: {exc}"]))

    class Alg:
        def __init__(self, name, group, tags):
            self._n, self._g, self._t = name, group, tags

        def displayName(self):  # noqa: N802
            return self._n

        def group(self):
            return self._g

        def tags(self):
            return self._t

    robust = search_words(Alg("Network Robustness", "Network Analysis", []))
    transit = search_words(Alg("Transit Frequency Map", "Transit", ["bus", "tram", "GTFS", "head-way"]))
    cases = [
        (robust, "bus", False), (transit, "bus", True), (transit, "headway", True),
        (transit, "head way", True), (transit, "freq", False), (transit, "frequency map", True),
        (transit, "gtfs transit", True), (robust, "robust", True),
    ]
    for words, query, expected in cases:
        if matches_query(words, query) != expected:
            failures.append(f"matcher {query!r} on {words} should be {expected}")
    dock.deleteLater()
    iface.window.deleteLater()
    _flush()
    if failures:
        raise AssertionError("; ".join(failures))


@check("contrast >= 4.5:1 for every dock text and button under three themes")
def check_contrast():
    from qgis.core import QgsProject
    from qgis.PyQt.QtGui import QFont
    from planx.dashboard_dock import PlanXDashboardDock
    # Cards in every tone: access mean 60 (warn), density, overall index.
    layers = [_layer("access", ("score", "n_reach"), [(30.0, 1.0), (60.0, 2.0), (90.0, 3.0)]),
              _layer("density", ("dens_ha", "value"), [(40.0, 1.0), (80.0, 2.0)])]
    QgsProject.instance().addMapLayers(layers)
    failures = []
    for theme in THEMES:
        QgsApplication.instance().setUITheme(theme)
        QgsApplication.setFont(QFont("Segoe UI", 9))
        iface = FakeIface()
        studio = _studio(iface)
        dashboard = PlanXDashboardDock(iface)
        for dock in (studio, dashboard):
            dock.resize(DOCK_WIDTH, 690)
            dock.show()
        _flush()
        for dock in (studio, dashboard):
            image = dock.grab().toImage()
            tag = type(dock).__name__
            for label, rect in _text_regions(dock):
                ratio = _ratio(image, rect)
                if ratio is not None and ratio < MIN_RATIO:
                    failures.append(f"{theme}/{tag}: {label} {ratio}:1")
            image.save(os.path.join(SHOTS, f"{tag}_{theme.replace(' ', '_')}.png"))
            dock.close()
            dock.deleteLater()
        iface.window.deleteLater()
        _flush()
    QgsApplication.instance().setUITheme("default")
    QgsProject.instance().removeMapLayers([layer.id() for layer in layers])
    _flush()
    if failures:
        raise AssertionError(f"{len(failures)} below {MIN_RATIO}:1: " + "; ".join(failures[:25]))


@check("contrast holds when the theme changes while the docks are open")
def check_live_theme_switch():
    from qgis.PyQt.QtGui import QFont
    from planx.dashboard_dock import PlanXDashboardDock
    QgsApplication.instance().setUITheme("default")
    QgsApplication.setFont(QFont("Segoe UI", 9))
    iface = FakeIface()
    docks = [_studio(iface), PlanXDashboardDock(iface)]
    for dock in docks:
        dock.resize(DOCK_WIDTH, 690)
        dock.show()
    _flush()
    failures = []
    for theme in ("Night Mapping", "default"):
        QgsApplication.instance().setUITheme(theme)
        _flush()
        for dock in docks:
            image = dock.grab().toImage()
            for label, rect in _text_regions(dock):
                ratio = _ratio(image, rect)
                if ratio is not None and ratio < MIN_RATIO:
                    failures.append(f"switched to {theme}: {type(dock).__name__} {label} {ratio}:1")
    for dock in docks:
        dock.close()
        dock.deleteLater()
    iface.window.deleteLater()
    _flush()
    if failures:
        raise AssertionError("; ".join(failures[:20]))


@check("both docks usable at 1366x728 (minimum width <= 340 px, nothing clipped)")
def check_widths():
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtGui import QFont
    from qgis.PyQt.QtWidgets import QCheckBox, QComboBox, QLabel, QPushButton
    from planx.dashboard_dock import PlanXDashboardDock
    QgsApplication.instance().setUITheme("default")
    QgsApplication.setFont(QFont("Segoe UI", 9))
    iface = FakeIface()
    docks = [_studio(iface), PlanXDashboardDock(iface)]
    failures = []
    for dock in docks:
        iface.window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    iface.window.show()
    iface.window.resizeDocks(docks, [DOCK_WIDTH, DOCK_WIDTH], Qt.Orientation.Horizontal)
    _flush()
    available_height = SCREEN[1] - 160  # title bar, menus, toolbars, status bar
    for dock in docks:
        tag = type(dock).__name__
        hint = dock.minimumSizeHint()
        if hint.width() > DOCK_WIDTH:
            failures.append(f"{tag} minimum width {hint.width()} px")
        if hint.height() > available_height:
            failures.append(f"{tag} minimum height {hint.height()} px")
        if dock.width() > DOCK_WIDTH + 8:
            failures.append(f"{tag} could not shrink to {DOCK_WIDTH} px (is {dock.width()})")
        body = dock.widget()
        for widget in body.findChildren(QPushButton) + body.findChildren(QCheckBox):
            if widget.isVisible() and widget.width() < widget.minimumSizeHint().width():
                failures.append(f"{tag}: '{widget.text()}' clipped ({widget.width()} < {widget.minimumSizeHint().width()})")
        for widget in body.findChildren(QLabel):
            if widget.isVisible() and not widget.wordWrap() and widget.width() < widget.minimumSizeHint().width():
                failures.append(f"{tag}: label '{widget.text()[:30]}' clipped")
        for combo in body.findChildren(QComboBox):
            if not combo.isVisible():
                continue
            if combo.minimumSizeHint().width() > 220:
                failures.append(f"{tag}: combo needs {combo.minimumSizeHint().width()} px")
            if hasattr(combo, "elided_text"):
                shown = combo.elided_text()
                if combo.fontMetrics().horizontalAdvance(shown) > combo.width():
                    failures.append(f"{tag}: combo text does not elide")
    studio = docks[0]
    if hasattr(studio.workflow_combo, "elided_text"):
        long_text = max((studio.workflow_combo.itemText(i) for i in range(studio.workflow_combo.count())), key=len)
        studio.workflow_combo.setCurrentText(long_text)
        studio.workflow_combo.setFixedWidth(150)
        if not studio.workflow_combo.elided_text().endswith("…"):
            failures.append("workflow combo shows its full text at 150 px instead of eliding")
    else:
        failures.append("workflow combo cannot elide")
    for dock in docks:
        dock.deleteLater()
    iface.window.deleteLater()
    _flush()
    if failures:
        raise AssertionError("; ".join(failures))


@check("tooltips short, rating link on the running version, Getting started has Demo City")
def check_text_and_links():
    from qgis.PyQt.QtWidgets import QPushButton
    iface = FakeIface()
    dock = _studio(iface)
    failures = []
    first = dock.tree.topLevelItem(0)
    names = [first.child(i).text(0) for i in range(first.childCount())]
    if first.text(0) != "Getting started" or "Generate Demo City" not in names:
        failures.append(f"first entry is {first.text(0)!r} with {names[:3]}")
    longest = ""
    for i in range(dock.tree.topLevelItemCount()):
        parent = dock.tree.topLevelItem(i)
        for j in range(parent.childCount()):
            tip = parent.child(j).toolTip(0)
            if len(tip) > len(longest):
                longest = tip
    if len(longest) > 260:
        failures.append(f"longest tool tooltip is {len(longest)} characters")
    rate = [b for b in dock.widget().findChildren(QPushButton) if b.objectName() == "planxRate"]
    if not rate:
        failures.append("no rating button")
    else:
        OPENED.clear()
        rate[0].click()
        expected = "v=" + _metadata_version()
        if not OPENED or not OPENED[-1].endswith(expected):
            failures.append(f"rating link {OPENED[-1] if OPENED else None} does not end in {expected}")
    dock.deleteLater()
    iface.window.deleteLater()
    _flush()
    if failures:
        raise AssertionError("; ".join(failures))


@check("dashboard: closed dock stops listening to the project")
def check_dashboard_disconnect():
    from qgis.core import QgsProject
    from planx.dashboard_dock import PlanXDashboardDock
    iface = FakeIface()
    dock = PlanXDashboardDock(iface)
    dock.show()
    _flush()
    dock.close()
    dock.deleteLater()
    _flush()
    layer = _layer("after_close", ("score", "n_reach"), [(50.0, 3.0)])
    QgsProject.instance().addMapLayer(layer)
    QgsProject.instance().removeMapLayer(layer.id())
    _flush()
    iface.window.deleteLater()
    _flush()


@check("studio: 'only tools for the active layer' follows the active layer; workflow steps by name")
def check_studio_follows_active_layer():
    from unittest.mock import patch
    from qgis.PyQt.QtCore import QObject, pyqtSignal

    class LayerSignals(QObject):
        currentLayerChanged = pyqtSignal(object)

    class LayerIface(FakeIface):
        def __init__(self):
            super().__init__()
            self.signals = LayerSignals()
            self.currentLayerChanged = self.signals.currentLayerChanged
            self.layer = None

        def activeLayer(self):  # noqa: N802 - QGIS API
            return self.layer

    def shown_ids(dock):
        ids = set()
        for index in range(dock.tree.topLevelItemCount()):
            parent = dock.tree.topLevelItem(index)
            if parent.text(0) in ("Getting started", "★ Favorites", "↻ Recent"):
                continue
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                if not child.isHidden():
                    ids.add(child.data(0, 256))  # Qt.UserRole
        return ids

    iface = LayerIface()
    dock = _studio(iface)
    try:
        points_layer = _layer("pts", ("v",), [(1.0,)])
        lines_layer = _layer("net", ("v",), [], geometry="LineString")
        iface.layer = points_layer
        dock.compatible_only.setChecked(True)
        on_points = shown_ids(dock)
        iface.layer = lines_layer
        iface.currentLayerChanged.emit(lines_layer)
        _flush()
        on_lines = shown_ids(dock)
        if "planx:spacesyntax" in on_points:
            raise AssertionError("space syntax (a line-network tool) offered for a point layer")
        if "planx:spacesyntax" not in on_lines:
            raise AssertionError("switching the active layer to lines did not bring space syntax back "
                                 f"({len(on_points)} tools before, {len(on_lines)} after)")
        if "planx:sunhours" in on_points:
            raise AssertionError("sun hours (a raster-only tool) offered for a point layer")
        from osgeo import gdal
        from qgis.core import QgsRasterLayer
        dem_path = os.path.join(tempfile.mkdtemp(prefix="planx-dem-", dir=PROFILE), "dem.tif")
        dem = gdal.GetDriverByName("GTiff").Create(dem_path, 4, 4, 1, gdal.GDT_Float32)
        dem.SetGeoTransform([500000.0, 10.0, 0.0, 4500040.0, 0.0, -10.0])
        dem = None
        raster_layer = QgsRasterLayer(dem_path, "dem")
        if not raster_layer.isValid():
            raise AssertionError("test DEM did not load")
        iface.layer = raster_layer
        iface.currentLayerChanged.emit(raster_layer)
        _flush()
        on_raster = shown_ids(dock)
        if not {"planx:viewshed", "planx:walkingslope", "planx:sunhours"} <= on_raster:
            raise AssertionError("tools that take a raster (and a vector) were hidden with a DEM "
                                 f"active: {sorted(on_raster)}")
        if "planx:spacesyntax" in on_raster:
            raise AssertionError("space syntax (a line-network tool) offered for a raster layer")
        iface.bar.reset_mock()
        import types
        fake_processing = types.SimpleNamespace(execAlgorithmDialog=lambda *_args, **_kwargs: None)
        with patch.dict(sys.modules, {"processing": fake_processing}):
            dock.workflow_combo.setCurrentIndex(0)
            dock._launch_workflow()
        messages = " ".join(str(call.args[1]) for call in iface.bar.pushInfo.call_args_list)
        if "Prepare Network" not in messages or "planx:" in messages:
            raise AssertionError(f"workflow step message is not a tool name: {messages!r}")
    finally:
        if hasattr(dock, "teardown"):
            dock.teardown()
        dock.deleteLater()
        _flush()
        iface.window.deleteLater()
        _flush()


@check("dashboard: cards follow layers added and removed without pressing Refresh")
def check_dashboard_live_cards():
    from qgis.core import QgsProject
    from qgis.PyQt.QtWidgets import QFrame
    from planx.dashboard_dock import PlanXDashboardDock
    iface = FakeIface()
    dock = PlanXDashboardDock(iface)
    dock.show()
    _flush()

    def cards():
        return [w for w in dock.findChildren(QFrame) if w.objectName() == "planxCard" and not w.isHidden()]

    try:
        if cards():
            raise AssertionError(f"cards before any PlanX layer: {len(cards())}")
        first = _layer("access_a", ("score", "n_reach"), [(20.0, 1.0), (40.0, 2.0)])
        QgsProject.instance().addMapLayer(first)
        _flush()
        if dock.combos["access"].currentData() != first.id() or not cards():
            raise AssertionError("a new access layer was selected but no card appeared until Refresh")
        second = _layer("access_b", ("score", "n_reach"), [(90.0, 3.0)])
        QgsProject.instance().addMapLayer(second)
        _flush()
        if dock.combos["access"].currentData() != first.id():
            raise AssertionError("adding a second layer changed the user's selection")
        QgsProject.instance().removeMapLayer(first.id())
        _flush()
        if dock.combos["access"].currentData() != second.id():
            raise AssertionError("removing the selected layer did not fall back to the other access layer")
        QgsProject.instance().removeMapLayer(second.id())
        _flush()
        if cards():
            raise AssertionError(f"{len(cards())} card(s) still shown for layers that were removed")
    finally:
        dock.teardown()
        dock.close()
        dock.deleteLater()
        QgsProject.instance().clear()
        _flush()
        iface.window.deleteLater()
        _flush()


@check("dashboard: a NaN or text score is skipped, the cards never read 'nan'")
def check_dashboard_nan_scores():
    from qgis.core import QgsProject
    from qgis.PyQt.QtWidgets import QLabel
    from planx.collect import collect
    from planx.dashboard_dock import PlanXDashboardDock
    layer = _layer("access_nan", ("score", "n_reach"), [(50.0, 1.0), (float("nan"), 2.0), (70.0, 3.0)])
    access, _balance, _adequacy, density = collect({"access": layer})
    if access is None or access["scores"] != [50.0, 70.0] or len(access["points"]) != 2:
        raise AssertionError(f"NaN score not skipped: {access}")
    iface = FakeIface()
    dock = PlanXDashboardDock(iface)
    dock.show()
    try:
        QgsProject.instance().addMapLayer(layer)
        _flush()
        dock.refresh()
        values = [w.text() for w in dock.findChildren(QLabel) if w.objectName() == "planxCardValue"]
        if not values or any("nan" in v.lower() for v in values) or "60" not in values:
            raise AssertionError(f"card values: {values}")
    finally:
        dock.teardown()
        dock.close()
        dock.deleteLater()
        QgsProject.instance().clear()
        _flush()
        iface.window.deleteLater()
        _flush()


@check("dashboard reachable from a PlanX action; plugin unload leaves nothing behind")
def check_dashboard_action_and_unload():
    from qgis.core import QgsProject
    from qgis.PyQt.QtWidgets import QDockWidget
    from planx.planx import PlanX
    registry = QgsApplication.processingRegistry()
    if registry.providerById("planx") is not None:
        registry.removeProvider(registry.providerById("planx"))
    iface = FakeIface()
    iface.window.show()
    plugin = PlanX(iface)
    plugin.initGui()
    actions = {a.text(): a for actions in iface.menu.values() for a in actions}
    action = actions.get("PlanX Dashboard")
    if action is None:
        raise AssertionError(f"no 'PlanX Dashboard' action in the menu: {sorted(actions)}")
    action.trigger()
    _flush()
    docks = [d for d in iface.window.findChildren(QDockWidget) if d.objectName() == "PlanXDashboardDock"]
    if not docks or not docks[0].isVisible():
        raise AssertionError("the action did not show the dashboard dock")
    dock = docks[0]
    layer = _layer("access", ("score", "n_reach"), [(30.0, 1.0), (60.0, 2.0), (90.0, 3.0)])
    QgsProject.instance().addMapLayer(layer)
    _flush()
    combo = dock.combos["access"]
    if combo.findData(layer.id()) < 0:
        raise AssertionError("the open dashboard did not pick up a new access layer")
    dock.close()
    _flush()
    action.trigger()
    _flush()
    if not dock.isVisible() or combo.findData(layer.id()) < 0:
        raise AssertionError("reopening the dashboard did not bring it back with the layer")
    plugin.open_dock()
    _flush()
    plugin.unload()
    _flush()
    QgsProject.instance().removeMapLayer(layer.id())
    QgsProject.instance().addMapLayer(_layer("after_unload", ("score", "n_reach"), [(1.0, 1.0)]))
    _flush()
    left = [d.objectName() for d in iface.window.findChildren(QDockWidget)]
    if left:
        raise AssertionError(f"docks left in the main window after unload: {left}")
    if any(iface.menu.values()) or iface.toolbar:
        raise AssertionError("menu or toolbar entries left after unload")
    if registry.providerById("planx") is not None:
        raise AssertionError("provider still registered after unload")
    QgsProject.instance().clear()
    _flush()


# --------------------------------------------------------------------------- #
LEGACY_INI = ""
SHOTS = ""


def main():
    global LEGACY_INI, SHOTS
    scratch = tempfile.mkdtemp(prefix="planx-docks-")
    SHOTS = os.environ.get("PLANX_DOCK_SHOTS") or os.path.join(scratch, "shots")
    os.makedirs(SHOTS, exist_ok=True)
    app = QgsApplication([], True, PROFILE)
    app.initQgis()
    try:
        from qgis.core import QgsNetworkAccessManager
        from qgis.PyQt.QtCore import QSettings, QUrl
        from qgis.PyQt.QtGui import QDesktopServices

        def guard(request):
            host = str(request.url().host()).lower()
            if host and host not in ("127.0.0.1", "localhost", "::1"):
                REFUSED.append(request.url().toString())
                request.setUrl(QUrl("http://127.0.0.1:9/refused"))

        QgsNetworkAccessManager.setRequestPreprocessor(guard)
        QDesktopServices.openUrl = staticmethod(lambda url: OPENED.append(url.toString()) or True)

        # The pre-4.23 store, redirected from the registry to a file so the
        # run never reads or writes the user's real values.
        LEGACY_INI = os.path.join(scratch, "legacy.ini")
        seed = QSettings(LEGACY_INI, QSettings.Format.IniFormat)
        seed.setValue("favorites", '["planx:democity"]')
        seed.setValue("recent", '["planx:spacesyntax"]')
        seed.sync()
        del seed
        import planx.studio_dock as studio_module
        real = QSettings
        studio_module.QSettings = lambda *args, **kwargs: real(LEGACY_INI, real.Format.IniFormat)

        from planx.provider import PlanXProvider
        # Keep the Python object: dropping it leaves the registry with
        # algorithms whose Python halves are gone (empty names, ':' ids).
        PROVIDERS.append(PlanXProvider())
        QgsApplication.processingRegistry().addProvider(PROVIDERS[-1])

        for func in (check_settings, check_search, check_contrast, check_live_theme_switch, check_widths,
                     check_text_and_links, check_studio_follows_active_layer,
                     check_dashboard_disconnect, check_dashboard_live_cards, check_dashboard_nan_scores,
                     check_dashboard_action_and_unload):
            func()
        if REFUSED:
            RESULTS.append(("no network", False, str(REFUSED)))
            print(f"FAIL network requests: {REFUSED}")
    except BaseException:
        traceback.print_exc()
        RESULTS.append(("harness", False, "crashed"))
    failed = [name for name, ok, _ in RESULTS if not ok]
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} dock checks passed", flush=True)
    sys.stdout.flush()
    shutil.rmtree(scratch, ignore_errors=True)
    shutil.rmtree(PROFILE, ignore_errors=True)  # best effort; QGIS may hold it
    # Leave without QGIS shutdown (see smoke_plugin.main for why).
    os._exit(min(len(failed), 100))


if __name__ == "__main__":
    main()

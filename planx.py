# -*- coding: utf-8 -*-
"""PlanX - Urban Analytics Studio: plugin shell.

Registers the Processing provider, the "PlanX Studio" dock that browses and
launches the toolset, and the "PlanX Dashboard" dock with the plan score
cards. All analytics live in Processing algorithms (see `algorithms/`), all
math lives in `engine/`.
"""
from __future__ import annotations

import os

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication

from .provider import PlanXProvider

PLUGIN_DIR = os.path.dirname(__file__)
MENU = "&PlanX"


class PlanX:
    """Plugin entry: Processing provider + Studio and Dashboard docks."""

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.dock = None
        self.dashboard = None
        self.actions = []

    # ------------------------------------------------------------------ #
    def initProcessing(self):
        if self.provider is None:
            self.provider = PlanXProvider()
            QgsApplication.processingRegistry().addProvider(self.provider)

    def _action(self, icon_name, text, tip, slot, toolbar=False):
        icon = QIcon(os.path.join(PLUGIN_DIR, "icons", icon_name)) if icon_name else QIcon()
        action = QAction(icon, text, self.iface.mainWindow())
        action.setObjectName("planx_" + "".join(ch for ch in text.lower() if ch.isalnum()))
        action.setToolTip(tip)
        action.triggered.connect(slot)
        if toolbar:
            self.iface.addToolBarIcon(action)
        self.iface.addPluginToMenu(MENU, action)
        self.actions.append(action)
        return action

    def initGui(self):
        self.initProcessing()
        self._action("icon.png", "PlanX Studio", "Open the PlanX Studio tool panel",
                     self.open_dock, toolbar=True)
        self._action(self._dashboard_icon(), "PlanX Dashboard",
                     "Open the PlanX Dashboard: plan score cards and the HTML report",
                     self.open_dashboard, toolbar=True)
        self._action(None, "★ Rate PlanX on GeoPhilo...", "Rate PlanX and leave feedback on GeoPhilo",
                     self.open_rating)

    @staticmethod
    def _dashboard_icon():
        for name in ("tool_performancereport.png", "tool_dashboard.png"):
            if os.path.exists(os.path.join(PLUGIN_DIR, "icons", name)):
                return name
        return "icon.png"

    def unload(self):
        for action in self.actions:
            self.iface.removeToolBarIcon(action)
            self.iface.removePluginMenu(MENU, action)
            action.setParent(None)
            action.deleteLater()
        self.actions = []
        for attr in ("dashboard", "dock"):
            dock = getattr(self, attr)
            if dock is None:
                continue
            teardown = getattr(dock, "teardown", None)
            if teardown is not None:
                teardown()
            self.iface.removeDockWidget(dock)
            dock.setParent(None)
            dock.deleteLater()
            setattr(self, attr, None)
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    # ------------------------------------------------------------------ #
    @staticmethod
    def open_rating():
        from .studio_dock import rate_url
        QDesktopServices.openUrl(QUrl(rate_url()))

    @staticmethod
    def _raise(dock):
        dock.show()
        dock.raise_()
        dock.activateWindow()

    def open_dock(self):
        if self.dock is None:
            try:
                from .studio_dock import PlanXStudioDock
                self.dock = PlanXStudioDock(self.iface, open_dashboard=self.open_dashboard)
                self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
            except Exception as exc:  # never break the plugin over the dock
                self.iface.messageBar().pushWarning("PlanX", f"Studio panel unavailable: {exc}")
                return
        self._raise(self.dock)

    def open_dashboard(self):
        if self.dashboard is None:
            try:
                from .dashboard_dock import PlanXDashboardDock
                self.dashboard = PlanXDashboardDock(self.iface)
                self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dashboard)
                if self.dock is not None:
                    self.iface.mainWindow().tabifyDockWidget(self.dock, self.dashboard)
            except Exception as exc:  # never break the plugin over the dock
                self.iface.messageBar().pushWarning("PlanX", f"Dashboard unavailable: {exc}")
                return
        self._raise(self.dashboard)

# -*- coding: utf-8 -*-
"""PlanX Plan Dashboard dock: live score cards + one-click HTML report.

Reads the output layers of the PlanX analytics straight from the project
(auto-detected by their field signatures), shows the plan score cards and
exports the same one-file HTML Plan Performance Report as the
``planx:performancereport`` algorithm.
"""
from __future__ import annotations

import os

from qgis.PyQt.QtCore import QEvent, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qgis.core import QgsProject, QgsVectorLayer

from .engine import report as rpt
from .engine import scenario as scn
from .studio_dock import ElidingComboBox, dock_qss, is_dark_theme, set_placeholder_colour, theme_tokens

PLUGIN_DIR = os.path.dirname(__file__)

from .collect import collect as _collect_layers  # noqa: E402
from .collect import layer_rows, matches as _matches  # noqa: F401,E402

_ROLES = (
    ("access", "Access scores"),
    ("balance", "Balance table"),
    ("facilities", "Facility adequacy"),
    ("demand", "Demand coverage"),
    ("density", "Density grid"),
)


class PlanXDashboardDock(QDockWidget):
    """Score cards over the PlanX output layers + HTML report export."""

    def __init__(self, iface):
        super().__init__("PlanX Dashboard")
        self.iface = iface
        self.setObjectName("PlanXDashboardDock")
        self.combos = {}
        self._project_connected = False
        self._tokens = theme_tokens()

        body = QWidget()
        body.setObjectName("planxDashboardBody")
        self.body = body
        outer = QVBoxLayout(body)
        outer.setContentsMargins(8, 8, 8, 8)
        header = QLabel("PlanX - Plan Performance Dashboard")
        header.setObjectName("planxHeader")
        header.setWordWrap(True)
        outer.addWidget(header)
        hint = QLabel("Run the PlanX tools first (access score, land-use "
                      "balance, facility adequacy, density grid). Their "
                      "output layers are found by their fields.")
        hint.setObjectName("planxHint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        form = QFormLayout()
        form.setVerticalSpacing(4)
        self.title_edit = QLineEdit("Urban Plan")
        form.addRow("Report title", self.title_edit)
        self.pop_edit = QLineEdit("")
        self.pop_edit.setPlaceholderText("optional")
        self.pop_edit.setToolTip("Planned population, used for per-capita figures.")
        form.addRow("Population", self.pop_edit)
        for role, label in _ROLES:
            combo = ElidingComboBox()
            combo.setMinimumContentsLength(6)
            self.combos[role] = combo
            form.addRow(label, combo)
        outer.addLayout(form)

        btn_row = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.setToolTip("Re-scan the project layers and recompute the cards.")
        refresh.clicked.connect(self.refresh)
        btn_row.addWidget(refresh)
        report_btn = QPushButton("HTML Report...")
        report_btn.setObjectName("planxAccent")
        report_btn.setToolTip("Save the one-file Plan Performance Report and open it.")
        report_btn.clicked.connect(self.save_report)
        btn_row.addWidget(report_btn)
        outer.addLayout(btn_row)

        scn_grid = QGridLayout()
        scn_grid.addWidget(QLabel("Scenario:"), 0, 0)
        self.snap_a_btn = QPushButton("Save A")
        self.snap_a_btn.setToolTip("Snapshot the current cards as scenario A (JSON next to the project).")
        self.snap_a_btn.clicked.connect(lambda: self.save_snapshot("a"))
        scn_grid.addWidget(self.snap_a_btn, 0, 1)
        self.snap_b_btn = QPushButton("Save B")
        self.snap_b_btn.setToolTip("Snapshot the current cards as scenario B (JSON next to the project).")
        self.snap_b_btn.clicked.connect(lambda: self.save_snapshot("b"))
        scn_grid.addWidget(self.snap_b_btn, 0, 2)
        self.compare_btn = QPushButton("Compare A/B")
        self.compare_btn.setToolTip("Compare the two saved snapshots metric by metric.")
        self.compare_btn.clicked.connect(self.compare_snapshots)
        scn_grid.addWidget(self.compare_btn, 0, 3)
        self.audit_btn = QPushButton("Audit...")
        self.audit_btn.setToolTip("Open the Batch Plan Auditor.")
        self.audit_btn.clicked.connect(self.open_auditor)
        scn_grid.addWidget(self.audit_btn, 1, 1)
        self.rank_btn = QPushButton("Rank...")
        self.rank_btn.setToolTip("Open Scenario Ranking for any number of saved snapshots.")
        self.rank_btn.clicked.connect(self.open_rank)
        scn_grid.addWidget(self.rank_btn, 1, 2, 1, 2)
        outer.addLayout(scn_grid)

        self.history_label = QLabel("")
        self.history_label.setWordWrap(True)
        self.history_label.setVisible(False)
        outer.addWidget(self.history_label)

        self.cards_host = QWidget()
        self.cards_host.setObjectName("planxCards")
        cards_col = QVBoxLayout(self.cards_host)
        cards_col.setContentsMargins(0, 6, 0, 0)
        cards_col.setSpacing(6)
        grid_host = QWidget()
        self.cards_grid = QGridLayout(grid_host)
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setSpacing(6)
        cards_col.addWidget(grid_host)
        self.compare_label = QLabel("")
        self.compare_label.setWordWrap(True)
        self.compare_label.setTextFormat(Qt.TextFormat.RichText)
        self.compare_label.setVisible(False)
        cards_col.addWidget(self.compare_label)
        cards_col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.cards_host)
        outer.addWidget(scroll, 1)

        self.apply_theme()
        self.setWidget(body)

        for combo in self.combos.values():
            combo.currentIndexChanged.connect(self._on_combo_changed)
        self._connect_project()
        self.refresh()

    # ------------------------------------------------------------------ #
    def apply_theme(self):
        self._tokens = theme_tokens()
        self._dark = is_dark_theme()
        self.body.setStyleSheet(dock_qss(self._tokens, "planxDashboardBody"))
        for edit in (self.title_edit, self.pop_edit):
            set_placeholder_colour(edit, self._tokens["placeholder"])

    def changeEvent(self, event):  # noqa: N802 - Qt override
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) \
                and getattr(self, "_dark", None) is not None and is_dark_theme() != self._dark:
            self.apply_theme()
            self._update_cards()

    def _on_combo_changed(self, *_args):
        self._update_cards()

    def _selection(self):
        return tuple(combo.currentData() for combo in self.combos.values())

    def _on_layers_changed(self, *_args):
        # A tool's output landing in the project is auto-selected, and a
        # removed layer drops out of its combo; the cards follow both, so they
        # never show a layer that is gone or hide one that just arrived.
        before = self._selection()
        self._populate_combos()
        if self._selection() != before:
            self._update_cards()

    def _connect_project(self):
        if self._project_connected:
            return
        project = QgsProject.instance()
        project.layersAdded.connect(self._on_layers_changed)
        project.layersRemoved.connect(self._on_layers_changed)
        self._project_connected = True

    def _disconnect_project(self):
        if not self._project_connected:
            return
        project = QgsProject.instance()
        for signal in (project.layersAdded, project.layersRemoved):
            try:
                signal.disconnect(self._on_layers_changed)
            except (TypeError, RuntimeError):
                continue
        self._project_connected = False

    def teardown(self):
        """Stop listening to the project; called on close and on plugin unload."""
        self._disconnect_project()

    def showEvent(self, event):  # noqa: N802 - Qt override
        if not self._project_connected:
            self._connect_project()
            self.refresh()
        super().showEvent(event)

    def closeEvent(self, event):  # noqa: N802 - Qt override
        self._disconnect_project()
        super().closeEvent(event)

    # ------------------------------------------------------------------ #
    def _vector_layers(self):
        return [lyr for lyr in QgsProject.instance().mapLayers().values()
                if isinstance(lyr, QgsVectorLayer)]

    def _populate_combos(self):
        layers = self._vector_layers()
        for role, combo in self.combos.items():
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("(none)", None)
            candidates = [lyr for lyr in layers if _matches(lyr, role)]
            for lyr in candidates:
                combo.addItem(lyr.name(), lyr.id())
            # Keep the user's pick while it exists; otherwise (first fill, or
            # the picked layer was removed) take the first matching layer.
            pick = combo.findData(current) if current else -1
            if pick < 0:
                pick = 1 if candidates else 0
            combo.setCurrentIndex(pick)
            combo.blockSignals(False)

    def _layer(self, role):
        layer_id = self.combos[role].currentData()
        return QgsProject.instance().mapLayer(layer_id) if layer_id else None

    def refresh(self):
        self._populate_combos()
        self._update_cards()

    # ------------------------------------------------------------------ #
    def _collect(self):
        """Read the selected layers into the engine's plain-data inputs."""
        return _collect_layers({role: self._layer(role)
                                for role in self.combos})

    def _update_cards(self):
        while self.cards_grid.count():
            item = self.cards_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        try:
            access, balance, adequacy, density = self._collect()
        except Exception as exc:
            self.cards_grid.addWidget(QLabel(f"Could not read layers: {exc}"), 0, 0)
            return
        a_sum = rpt.access_summary(access["scores"]) if access else None
        b_sum = rpt.balance_summary(balance) if balance is not None else None
        q_sum = (rpt.adequacy_summary(adequacy["facilities"], adequacy["demand"])
                 if adequacy else None)
        d_sum = rpt.density_summary(density["values"]) if density else None
        cards = rpt.report_cards(a_sum, b_sum, q_sum, d_sum)
        if not cards:
            empty = QLabel("No PlanX output layers found yet - run a tool, "
                           "then Refresh.")
            empty.setWordWrap(True)
            self.cards_grid.addWidget(empty, 0, 0)
            return
        for i, card in enumerate(cards):
            self.cards_grid.addWidget(self._card_widget(card), i // 2, i % 2)

    def _card_widget(self, card) -> QFrame:
        frame = QFrame()
        frame.setObjectName("planxCard")
        tone = card.get("tone", "info")
        stripe = rpt.TONE_COLORS.get(tone, rpt.TONE_COLORS["info"])
        # The report's tone colours are for fills and stripes; several are
        # below 4.5:1 as text on a card, so the value takes a darker (light
        # theme) or lighter (dark theme) shade of the same tone.
        text_colour = self._tokens.get(tone, self._tokens["info"])
        frame.setStyleSheet(f"QFrame#planxCard {{ border-top: 3px solid {stripe}; }}")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(1)
        label = QLabel(card["label"].upper())
        label.setObjectName("planxCardLabel")
        label.setWordWrap(True)
        value = QLabel(card["value"])
        value.setObjectName("planxCardValue")
        value.setStyleSheet(f"color: {text_colour}; font-size: 20px; font-weight: bold;")
        sub = QLabel(card["sub"])
        sub.setObjectName("planxCardSub")
        sub.setWordWrap(True)
        for w in (label, value, sub):
            lay.addWidget(w)
        return frame

    # ------------------------------------------------------------------ #
    def _snapshot_dir(self) -> str:
        home = QgsProject.instance().homePath()
        if home and os.path.isdir(home):
            return home
        import tempfile
        return tempfile.gettempdir()

    def snapshot_path(self, side: str) -> str:
        return os.path.join(self._snapshot_dir(),
                            f"planx_scenario_{side.lower()}.json")

    def _current_metrics(self):
        access, balance, adequacy, density = self._collect()
        a_sum = rpt.access_summary(access["scores"]) if access else None
        b_sum = rpt.balance_summary(balance) if balance is not None else None
        q_sum = (rpt.adequacy_summary(adequacy["facilities"], adequacy["demand"])
                 if adequacy else None)
        d_sum = rpt.density_summary(density["values"]) if density else None
        overall = rpt.overall_score(a_sum, b_sum, q_sum)
        return scn.metrics_from_summaries(a_sum, b_sum, q_sum, d_sum, overall)

    def save_snapshot(self, side: str):
        try:
            metrics = self._current_metrics()
        except Exception as exc:
            self.iface.messageBar().pushWarning(
                "PlanX", f"Could not read layers: {exc}")
            return
        if not metrics:
            self.iface.messageBar().pushWarning(
                "PlanX", "Nothing to snapshot - select at least one PlanX "
                "output layer first.")
            return
        name = (self.title_edit.text() or "Urban Plan") + f" {side.upper()}"
        snap = scn.snapshot(name, metrics)
        path = self.snapshot_path(side)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(scn.to_json(snap))
        except OSError as exc:
            self.iface.messageBar().pushWarning(
                "PlanX", f"Could not write the snapshot: {exc}")
            return
        self._append_history(name, metrics)
        self.iface.messageBar().pushSuccess(
            "PlanX", f"Scenario {side.upper()} saved ({len(metrics)} "
            f"metrics): {path}")

    # ------------------------------------------------------------------ #
    _SPARK = "▁▂▃▄▅▆▇█"

    def history_path(self) -> str:
        return os.path.join(self._snapshot_dir(), "planx_scenario_history.json")

    def _append_history(self, name: str, metrics: dict):
        import json
        ppi = metrics.get("plan_performance_index")
        if ppi is None:
            return
        entries = []
        path = self.history_path()
        try:
            with open(path, "r", encoding="utf-8") as fh:
                entries = json.load(fh)
        except (OSError, ValueError):
            entries = []
        if not isinstance(entries, list):
            entries = []
        entries.append({"name": name, "ppi": round(float(ppi), 2)})
        entries = entries[-24:]
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(entries, fh)
        except OSError:
            return
        self._show_history(entries)

    def _show_history(self, entries):
        vals = [e.get("ppi") for e in entries
                if isinstance(e, dict) and e.get("ppi") is not None][-8:]
        if len(vals) < 2:
            return
        lo, hi = min(vals), max(vals)
        span = (hi - lo) or 1.0
        spark = "".join(
            self._SPARK[min(7, int((v - lo) / span * 7.999))] for v in vals)
        self.history_label.setText(
            f"Index history: {spark}  ({vals[0]:g} → {vals[-1]:g} "
            f"over {len(vals)} snapshots)")
        self.history_label.setVisible(True)

    def open_auditor(self):
        try:
            import processing
            processing.execAlgorithmDialog("planx:planaudit", {})
        except Exception as exc:
            self.iface.messageBar().pushWarning(
                "PlanX", f"Could not open the auditor: {exc}")

    def open_rank(self):
        try:
            import processing
            processing.execAlgorithmDialog("planx:scenariorank", {})
        except Exception as exc:
            self.iface.messageBar().pushWarning(
                "PlanX", f"Could not open Scenario Ranking: {exc}")

    def compare_snapshots(self):
        snaps = []
        for side in ("a", "b"):
            path = self.snapshot_path(side)
            if not os.path.exists(path):
                self.iface.messageBar().pushWarning(
                    "PlanX", f"No scenario {side.upper()} snapshot yet - "
                    f"run the tools for that alternative and press "
                    f"'Save {side.upper()}' first.")
                return
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    snaps.append(scn.from_json(fh.read()))
            except (OSError, ValueError) as exc:
                self.iface.messageBar().pushWarning(
                    "PlanX", f"Could not read scenario {side.upper()}: {exc}")
                return
        snap_a, snap_b = snaps
        rows = scn.compare(snap_a, snap_b)
        self.compare_label.setText(self._compare_html(
            rows, snap_a["name"], snap_b["name"]))
        self.compare_label.setVisible(True)

    def _compare_html(self, rows, name_a: str, name_b: str) -> str:
        from html import escape
        tokens = getattr(self, "_tokens", None) or theme_tokens()
        good, bad, grey = tokens["good"], tokens["bad"], tokens["muted"]
        out = ["<b>Scenario comparison</b><br/>",
               f"<i>{escape(scn.score_line(rows, name_a, name_b))}</i>",
               "<table cellpadding='3' width='100%'>",
               f"<tr><th align='left'>Metric</th>"
               f"<th align='right'>{escape(name_a)}</th>"
               f"<th align='right'>{escape(name_b)}</th>"
               f"<th align='right'>&Delta;</th></tr>"]
        for r in rows:
            delta = r["delta"]
            if delta is None or r["better"] in ("tie", "n/a"):
                color, arrow = grey, ""
            else:
                color = good if r["better"] == "B" else bad
                arrow = "&#9650;" if delta > 0 else "&#9660;"

            def fmt(v):
                return "-" if v is None else f"{v:,.1f}"

            dtxt = "-" if delta is None else f"{arrow} {delta:+,.1f}"
            out.append(
                f"<tr><td>{escape(r['label'])}</td>"
                f"<td align='right'>{fmt(r['a'])}</td>"
                f"<td align='right'>{fmt(r['b'])}</td>"
                f"<td align='right' style='color:{color}'>{dtxt}</td></tr>")
        out.append("</table>")
        return "".join(out)

    # ------------------------------------------------------------------ #
    def save_report(self):
        try:
            access, balance, adequacy, density = self._collect()
        except Exception as exc:
            self.iface.messageBar().pushWarning("PlanX", f"Could not read layers: {exc}")
            return
        if access is None and balance is None and adequacy is None:
            self.iface.messageBar().pushWarning(
                "PlanX", "Nothing to report - select at least one PlanX "
                "output layer (access scores, balance table or facility "
                "adequacy).")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Plan Performance Report",
            os.path.join(os.path.expanduser("~"), "plan_performance_report.html"),
            "HTML files (*.html)")
        if not path:
            return
        try:
            population = float(self.pop_edit.text().replace(",", "."))
        except ValueError:
            population = None
        from .algorithms.alg_performance_report import _plugin_version
        html = rpt.build_html(
            self.title_edit.text() or "Urban Plan", population=population,
            access=access, balance=balance, adequacy=adequacy,
            density=density, plugin_version=_plugin_version())
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(html)
        except OSError as exc:
            self.iface.messageBar().pushWarning("PlanX", f"Could not write report: {exc}")
            return
        self.iface.messageBar().pushSuccess(
            "PlanX", f"Plan Performance Report saved: {path}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

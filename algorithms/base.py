# -*- coding: utf-8 -*-
"""Shared base class and helpers for PlanX Processing algorithms."""
from __future__ import annotations

import contextlib
import functools
import json
import math
import os
import re

import numpy as np

from qgis.PyQt.QtCore import QCoreApplication, QVariant
from qgis.PyQt.QtGui import QColor, QIcon
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateTransform,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingLayerPostProcessorInterface,
    QgsProject,
    QgsGraduatedSymbolRenderer,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSymbol,
)

from ..engine.provenance import build_manifest

#: Post-processors that decorate file outputs when QGIS loads them. QGIS keeps
#: only a raw pointer to a Python post-processor, so each one is kept alive
#: here (never rotated: batch runs load every result at the end).
_DEFERRED_DECORATIONS: list = []


class _DeferredDecoration(QgsProcessingLayerPostProcessorInterface):
    """Runs the result decoration on the layer QGIS loads.

    Holds plain values, not the algorithm: QGIS may delete the algorithm's
    C++ object before the result is loaded, and ``id()`` on a deleted
    algorithm raises, which silently skipped the whole decoration.
    """

    def __init__(self, algorithm_id, audit, render_field, aliases=None, directions=None):
        super().__init__()
        self._algorithm_id = algorithm_id
        self._audit = audit
        self._render_field = render_field
        self._aliases = dict(aliases or {})
        self._directions = dict(directions or {})

    def postProcessLayer(self, layer, context, feedback):
        if layer is None:
            return
        try:
            decorate_result_layer(layer, self._algorithm_id, self._audit, self._render_field,
                                  self._aliases, self._directions)
        except Exception as exc:  # noqa: BLE001 - styling must never fail a finished run
            if feedback is not None:
                feedback.reportError(f"Could not style the loaded output: {exc}", False)
from ..engine import graphs

PLUGIN_DIR = os.path.dirname(os.path.dirname(__file__))
#: Single definition of the published manual URL. Every Help button
#: (helpUrl() below) and both Studio dock documentation actions resolve
#: through this constant, so it must name the host that is actually live:
#: it moved off yusufeminoglu.github.io and only metadata.txt was updated,
#: which left all 69 deep links returning 404. studio_dock.py imports this
#: rather than repeating the literal.
DOC_BASE_URL = "https://geophilo.com/planx/manual.html"

GROUP_NETWORK = ("Network Analysis", "network")
GROUP_CENTRALITY = ("Centrality and Space Syntax", "centrality")
GROUP_MORPHOLOGY = ("Urban Morphology", "morphology")
GROUP_ACCESS = ("Accessibility", "accessibility")
GROUP_MICRO = ("Microclimate", "microclimate")
GROUP_STANDARDS = ("Plan Standards and QA", "standards")
GROUP_REPORT = ("Reporting and Dashboard", "reporting")
GROUP_OPTIMIZE = ("Optimization", "optimization")
GROUP_EQUITY = ("Equity", "equity")
GROUP_WALK = ("Walkability", "walkability")
GROUP_TRANSIT = ("Transit", "transit")
GROUP_VISIBILITY = ("Visibility", "visibility")
GROUP_POPULATION = ("Population and Housing", "population")
GROUP_GREEN = ("Green Infrastructure", "green")
GROUP_GROWTH = ("Urban Growth", "growth")
GROUP_CYCLE = ("Cycling", "cycling")
GROUP_HAZARD = ("Hazard Screening", "hazard")
GROUP_DEMAND = ("Travel Demand", "demand")
GROUP_SEISMIC = ("Seismic Risk", "seismic")


#: Message of the exception every PlanX tool raises when the user cancels.
CANCELLED_MESSAGE = ("Cancelled by the user - the run stopped before it finished, "
                     "so no result was produced.")

# --------------------------------------------------------------------------- #
# Readable field names
# --------------------------------------------------------------------------- #
#: Field-name patterns whose meaning is the same in every tool that writes them.
#: The radius suffix of the space syntax measures is carried into the label.
_ALIAS_PATTERNS = (
    (re.compile(r"^NAIN_(.+)$"), "Normalised angular integration (radius {})"),
    (re.compile(r"^NACH_(.+)$"), "Normalised angular choice (radius {})"),
    (re.compile(r"^CH_(.+)$"), "Angular choice (radius {})"),
    (re.compile(r"^TD_(.+)$"), "Angular total depth (radius {})"),
    (re.compile(r"^MD_(.+)$"), "Angular mean depth (radius {})"),
    (re.compile(r"^NC_(.+)$"), "Node count (radius {})"),
    (re.compile(r"^reach_(\d+)min$"), "Categories reached within {} min"),
)

#: Output fields shared by several tools, named once.
COMMON_ALIASES = {
    "connectivity": "Connectivity (segments met)",
    "walk_score": "Walk score (0-100, higher is better)",
    "score": "Access score (0-100, higher is better)",
    "n_reach": "Categories reached",
    "gravity": "Gravity access (0-100)",
    "mean_min": "Mean minutes to a category",
    "len_m": "Length (m)",
    "band": "Band (break reached)",
    "cost_from": "Band starts at",
    "break": "Break",
    "pedshed": "Pedshed ratio (network / circle area)",
    "street_len": "Street length reached",
    "circle_area": "Circle area",
    "net_area": "Catchment area",
    "production": "Trip productions",
    "attraction": "Trip attractions",
    "origin_id": "Origin zone",
    "dest_id": "Destination zone",
    "flow": "Trips",
    "ptal": "PTAL band",
    "ptal_ai": "PTAL accessibility index",
    "ptal_rank": "PTAL band rank (higher is better)",
}

_UNIT_SUFFIXES = (("_m2", "(m²)"), ("_km2", "(km²)"), ("_pct", "(%)"),
                  ("_min", "(min)"), ("_km", "(km)"), ("_m", "(m)"))


def readable_alias(name, aliases=None):
    """The label a planner reads for output field ``name``."""
    if aliases and name in aliases:
        return aliases[name]
    if name in COMMON_ALIASES:
        return COMMON_ALIASES[name]
    for pattern, label in _ALIAS_PATTERNS:
        match = pattern.match(name)
        if match:
            return label.format(match.group(1))
    stem, unit = name, ""
    for suffix, text in _UNIT_SUFFIXES:
        if stem.lower().endswith(suffix) and len(stem) > len(suffix):
            stem, unit = stem[: -len(suffix)], " " + text
            break
    words = stem.replace("_", " ").strip()
    return (words[:1].upper() + words[1:] if words else name) + unit


# --------------------------------------------------------------------------- #
# Default legend: which way is good
# --------------------------------------------------------------------------- #
#: Five-class ramps. "better": low values are the bad end (red), high the good
#: end (green). "worse" is its mirror. "neutral" is the depthmapX / space syntax
#: blue-to-red intensity ramp for quantities that are neither good nor bad.
#: Both end classes are dark enough to read on a white map (contrast >= 3:1).
RAMPS = {
    "better": ("#c0392b", "#e67e22", "#f1c40f", "#7cb342", "#1e7d3a"),
    "worse": ("#1e7d3a", "#7cb342", "#f1c40f", "#e67e22", "#c0392b"),
    "neutral": ("#2b5fad", "#4fa3c7", "#f2c94c", "#f08a3c", "#c8211f"),
}

#: Name tokens, checked in this order: intensity measures first (an integration
#: value is not a "score" however high), then harm, then benefit.
_NEUTRAL_TOKENS = ("nain", "nach", "choice", "integr", "centrality", "betweenness",
                   "closeness", "connectivity")
_WORSE_TOKENS = ("risk", "stress", "prob", "deficit", "shortfall", "noise", "loss",
                 "damage", "debris", "casualt", "cas_", "exposure", "hazard", "pga",
                 "disp", "vc_", "delay", "unserved", "critical", "cost", "_min",
                 "minutes", "travel_time", "emission", "pm25", "no2", "heat", "flood",
                 "slope", "gap")
_BETTER_TOKENS = ("score", "access", "acc_", "coverage", "comfort", "pedshed", "ptal",
                  "reach", "adequa", "served", "green", "walk")


def field_direction(name, overrides=None):
    """'better', 'worse' or 'neutral' for output field ``name``."""
    if overrides:
        for key, value in overrides.items():
            if key.lower() == name.lower():
                return value
    low = name.lower()
    for tokens, direction in ((_NEUTRAL_TOKENS, "neutral"), (_WORSE_TOKENS, "worse"),
                              (_BETTER_TOKENS, "better")):
        if any(token in low for token in tokens):
            return direction
    return "neutral"


#: Fields drawn as ordered categories (one colour per value) rather than
#: quantile classes: a service-area band is a step, not a continuum.
CATEGORICAL_FIELDS = ("band", "break")


def _ramp_colour(ramp, position):
    """Colour at ``position`` in [0, 1] along a ramp, linearly interpolated."""
    position = min(max(float(position), 0.0), 1.0) * (len(ramp) - 1)
    lo = int(math.floor(position))
    hi = min(lo + 1, len(ramp) - 1)
    t = position - lo
    a, b = QColor(ramp[lo]), QColor(ramp[hi])
    return QColor(int(round(a.red() + (b.red() - a.red()) * t)),
                  int(round(a.green() + (b.green() - a.green()) * t)),
                  int(round(a.blue() + (b.blue() - a.blue()) * t)))


def decorate_result_layer(layer, algorithm_id, audit, render_field=None, aliases=None,
                          directions=None):
    """Provenance properties, readable field aliases and the default renderer."""
    if audit:
        layer.setCustomProperty("planx/algorithm_id", algorithm_id)
        layer.setCustomProperty("planx/analysis_fingerprint", audit["analysis_fingerprint"])
        layer.setCustomProperty("planx/provenance_json", json.dumps(audit, ensure_ascii=False, sort_keys=True))
    fields = layer.fields() if hasattr(layer, "fields") else []
    for index, field in enumerate(fields):
        with contextlib.suppress(AttributeError, TypeError):
            layer.setFieldAlias(index, readable_alias(field.name(), aliases))
    PlanXAlgorithm._apply_default_renderer(layer, fields, render_field, directions)


class PlanXAlgorithm(QgsProcessingAlgorithm):
    """Base: per-tool icon, translation helper and geometry extraction."""

    GROUP = GROUP_NETWORK
    #: per-tool icon file under icons/ (falls back to the plugin icon)
    ICON = ""

    #: Optional name of the output field the default renderer must colour.
    #: Left None, the renderer falls back to its preference-token heuristic,
    #: which is what every tool written before this attribute existed relies
    #: on. Set it where the field worth colouring does not happen to contain
    #: one of those tokens - naming a ground-motion field "risk" to satisfy a
    #: substring search would put the heuristic's vocabulary into the data.
    RENDER_FIELD = None

    #: Optional {output field: "better" | "worse" | "neutral"} - which way is
    #: good for a field where the name-token default in field_direction()
    #: would read it wrongly. Drives the colour ramp of the default legend.
    FIELD_DIRECTIONS = None

    #: Optional {output field: readable label}; overrides COMMON_ALIASES.
    FIELD_ALIASES = None

    def __init__(self):
        super().__init__()
        self._planx_existing_layers = set()
        self._planx_audit = None
        #: Set by a run that knows its render field or labels only once it has
        #: read its parameters (space syntax radii, access-score layer names).
        self._planx_render_field = None
        self._planx_aliases = {}

    def __init_subclass__(cls, **kwargs):
        """Make a cancelled run fail instead of returning a partial layer.

        Most tools stop their loops with ``if feedback.isCanceled(): break``
        and then write whatever was computed - a half-filled layer that reads
        exactly like a result. Every subclass's processAlgorithm is wrapped
        once here so that, whatever the loop does, a run whose feedback is
        cancelled ends in QgsProcessingException (also when the partial state
        made the code fail some other way first).
        """
        super().__init_subclass__(**kwargs)
        original = cls.__dict__.get("processAlgorithm")
        if original is None or getattr(original, "_planx_cancel_guard", False):
            return

        @functools.wraps(original)
        def guarded(self, parameters, context, feedback):
            try:
                result = original(self, parameters, context, feedback)
            except Exception as exc:
                if feedback is not None and feedback.isCanceled():
                    raise QgsProcessingException(CANCELLED_MESSAGE) from exc
                raise
            if feedback is not None and feedback.isCanceled():
                raise QgsProcessingException(CANCELLED_MESSAGE)
            return result

        guarded._planx_cancel_guard = True
        cls.processAlgorithm = guarded

    @staticmethod
    def check_cancel(feedback):
        """Raise the standard cancel exception when ``feedback`` is cancelled."""
        if feedback is not None and feedback.isCanceled():
            raise QgsProcessingException(CANCELLED_MESSAGE)

    def tags(self):
        """Search words for the toolbox and the Studio dock (see _tags.py)."""
        from ._tags import tags_for
        return tags_for(self.name(), self.group())

    def tr(self, text: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, text)

    def icon(self) -> QIcon:
        if self.ICON:
            path = os.path.join(PLUGIN_DIR, "icons", self.ICON)
            if os.path.exists(path):
                return QIcon(path)
        path = os.path.join(PLUGIN_DIR, "icons", "icon.png")
        return QIcon(path) if os.path.exists(path) else super().icon()

    def group(self) -> str:
        return self.GROUP[0]

    def groupId(self) -> str:
        return self.GROUP[1]

    def helpUrl(self) -> str:
        return DOC_BASE_URL + "#" + self.name()

    # ------------------------------------------------------------------ #
    # Shared result audit and presentation
    # ------------------------------------------------------------------ #
    def prepareAlgorithm(self, parameters, context, feedback):
        store = context.temporaryLayerStore()
        self._planx_existing_layers = set(store.mapLayers()) | set(QgsProject.instance().mapLayers())
        clean_parameters = {}
        inputs = []
        for key, value in parameters.items():
            definition = self.parameterDefinition(str(key))
            if (definition is not None and hasattr(definition, "isDestination")
                    and definition.isDestination()):
                clean_parameters[str(key)] = "<output>"
                continue
            layer_value = value
            if isinstance(value, str):
                candidate = context.getMapLayer(value)
                if candidate is not None:
                    layer_value = candidate
            if hasattr(layer_value, "sourceCrs") and hasattr(layer_value, "source"):
                extent = layer_value.extent()
                layer_input = {
                    "parameter": str(key), "source": str(layer_value.source()),
                    "crs": layer_value.sourceCrs().authid(),
                    "extent": [extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum()],
                }
                if hasattr(layer_value, "featureCount"):
                    layer_input["feature_count"] = int(layer_value.featureCount())
                if hasattr(layer_value, "fields"):
                    layer_input["fields"] = [field.name() for field in layer_value.fields()]
                inputs.append(layer_input)
                clean_parameters[str(key)] = {"layer": str(layer_value.sourceName())}
            else:
                clean_parameters[str(key)] = self._audit_value(value)
        self._planx_audit = build_manifest(self.id(), clean_parameters, inputs, self._plugin_version())
        return True

    def postProcessAlgorithm(self, context, feedback):
        store = context.temporaryLayerStore()
        # This run's outputs: the temporary store, plus any project layer QGIS
        # was asked to load as a result. Every other layer that appeared in
        # the project while the tool ran (one the user added, another tool's
        # result) is not ours: decorating it stamped PlanX provenance on it,
        # replaced its field aliases and restyled it.
        to_load = set(context.layersToLoadOnCompletion())
        candidates = dict(store.mapLayers())
        for layer_id, layer in QgsProject.instance().mapLayers().items():
            if layer_id in to_load:
                candidates[layer_id] = layer
        for layer_id, layer in candidates.items():
            if layer_id in self._planx_existing_layers or layer is None:
                continue
            self._decorate_layer(layer)
        # A GeoPackage or Shapefile output is in neither store yet: QGIS opens
        # it from disk after this method returns, so the renderer, aliases and
        # provenance set above never reached it. Decorate it on load instead.
        for layer_ref in context.layersToLoadOnCompletion():
            if store.mapLayer(layer_ref) is not None or QgsProject.instance().mapLayer(layer_ref) is not None:
                continue
            details = context.layerToLoadOnCompletionDetails(layer_ref)
            if details.postProcessor() is not None:
                continue
            processor = _DeferredDecoration(self.id(), self._planx_audit,
                                            self._render_choice(), self._alias_map(),
                                            getattr(self, "FIELD_DIRECTIONS", None))
            _DEFERRED_DECORATIONS.append(processor)
            details.setPostProcessor(processor)
        return {}

    @staticmethod
    def _audit_value(value):
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, (list, tuple)):
            return [PlanXAlgorithm._audit_value(item) for item in value]
        return str(value)

    @staticmethod
    def _plugin_version():
        try:
            with open(os.path.join(PLUGIN_DIR, "metadata.txt"), encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("version="):
                        return line.split("=", 1)[1].strip()
        except OSError:
            return ""
        return ""

    def _render_choice(self):
        return self._planx_render_field or getattr(self, "RENDER_FIELD", None)

    def _alias_map(self):
        aliases = dict(getattr(self, "FIELD_ALIASES", None) or {})
        aliases.update(self._planx_aliases or {})
        return aliases

    def _decorate_layer(self, layer):
        decorate_result_layer(layer, self.id(), self._planx_audit, self._render_choice(),
                              self._alias_map(), getattr(self, "FIELD_DIRECTIONS", None))

    @staticmethod
    def _apply_default_renderer(layer, fields, preferred_field=None, directions=None):
        if not fields or not hasattr(layer, "geometryType"):
            return
        preferred = ("score", "risk", "access", "criticality", "centrality", "coverage", "prob", "index", "cost")
        numeric = [field.name() for field in fields if field.isNumeric()]
        if preferred_field:
            candidates = ((preferred_field,) if isinstance(preferred_field, str)
                          else tuple(preferred_field))
            field_name = next((name for name in candidates if name in numeric), None)
        else:
            field_name = next((name for name in reversed(numeric) if any(token in name.lower() for token in preferred)), None)
        if field_name is None:
            return
        values = [feature[field_name] for feature in layer.getFeatures() if feature[field_name] is not None]
        try:
            values = sorted(float(value) for value in values)
        except (TypeError, ValueError):
            return
        values = [value for value in values if math.isfinite(value)]
        if len(values) < 2 or values[0] == values[-1]:
            return
        if field_name.lower() in CATEGORICAL_FIELDS:
            PlanXAlgorithm._apply_categories(layer, field_name, values)
            return
        colors = RAMPS.get(field_direction(field_name, directions), RAMPS["neutral"])
        ranges = []
        for lo, hi, color in PlanXAlgorithm._quantile_classes(values, colors):
            symbol = QgsSymbol.defaultSymbol(layer.geometryType())
            if symbol is None:
                return
            symbol.setColor(QColor(color))
            ranges.append(QgsRendererRange(lo, hi, symbol, f"{lo:.3g} – {hi:.3g}"))
        layer.setRenderer(QgsGraduatedSymbolRenderer(field_name, ranges))
        layer.triggerRepaint()

    @staticmethod
    def _apply_categories(layer, field_name, values):
        """One colour per distinct value, the nearest band darkest green."""
        distinct = sorted(set(values))
        if len(distinct) > 12:
            return
        categories = []
        for i, value in enumerate(distinct):
            symbol = QgsSymbol.defaultSymbol(layer.geometryType())
            if symbol is None:
                return
            position = i / (len(distinct) - 1) if len(distinct) > 1 else 0.0
            symbol.setColor(_ramp_colour(RAMPS["worse"], position))
            categories.append(QgsRendererCategory(value, symbol, f"{value:g}"))
        layer.setRenderer(QgsCategorizedSymbolRenderer(field_name, categories))
        layer.triggerRepaint()

    @staticmethod
    def _quantile_classes(values, colors):
        """Quantile class limits over sorted ``values``, one colour per class.

        Equal-count positions on a column with many tied values - zeros on a
        volume layer, a band index - repeat the same limit, and the renderer
        then carried several identical ``0 - 0`` classes, each painting the
        first matching range and leaving the legend with duplicate entries.
        Repeated limits are merged here, so a column with three distinct
        quantiles gets three classes, coloured from the ends of the ramp
        inward so the lowest and highest classes keep the extreme colours.
        """
        n = len(colors)
        limits = [values[int(index * (len(values) - 1) / n)] for index in range(n + 1)]
        unique = []
        for limit in limits:
            if not unique or limit > unique[-1]:
                unique.append(limit)
        classes = len(unique) - 1
        if classes < 1:
            return []
        if classes == 1:
            picks = [n - 1]
        else:
            picks = [int(round(i * (n - 1) / (classes - 1))) for i in range(classes)]
        return [(unique[i], unique[i + 1], colors[picks[i]]) for i in range(classes)]

    # ------------------------------------------------------------------ #
    # Geometry helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def require_projected(source, name: str):
        crs = source.sourceCrs()
        if crs.isValid() and crs.isGeographic():
            raise QgsProcessingException(
                f"'{name}' uses a geographic CRS ({crs.authid()}). PlanX "
                "analytics need metric coordinates - reproject the layer to "
                "a projected CRS (e.g. the local UTM zone) first."
            )

    @staticmethod
    def source_polylines(source, feedback=None, min_length: float = 1e-6,
                         target_crs=None, transform_context=None):
        """Explode a line source into single-part polylines.

        Returns (polylines, features): ``polylines`` is a list of (k, 2)
        float arrays; ``features`` is the parent QgsFeature for each part.

        Coordinates come back in the source layer's own CRS unless
        ``target_crs`` is given, in which case every geometry is transformed
        into it first. Pass it whenever the polylines are to be measured
        against something else - a distance in the layer's own units is only
        that layer's units, and mixing two projected CRSs (or a projected CRS
        in feet) yields numbers that are wrong without ever looking wrong.
        Callers that only want the geometry in place can leave both unset.
        """
        xform = None
        if target_crs is not None and source.sourceCrs() != target_crs:
            xform = QgsCoordinateTransform(source.sourceCrs(), target_crs,
                                           transform_context)
        polylines, features = [], []
        for f in source.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            g = QgsGeometry(g)
            if xform is not None:
                g.transform(xform)
            parts = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            for part in parts:
                if len(part) < 2:
                    continue
                arr = np.asarray([(p.x(), p.y()) for p in part], dtype=np.float64)
                seg = np.diff(arr, axis=0)
                if float(np.hypot(seg[:, 0], seg[:, 1]).sum()) <= min_length:
                    continue
                polylines.append(arr)
                features.append(f)
        if not polylines:
            raise QgsProcessingException("No usable line geometry found in the network layer.")
        return polylines, features

    @classmethod
    def network_graph(cls, source, cost_field="", feedback=None,
                      min_length: float = 1e-6, use_prepared_costs=True):
        """Build a graph and honour fields produced by Prepare Network.

        ``dir_code`` uses -1/0/1 for reverse/both/forward.  If callers do
        not choose a cost field, the standardized ``cost_fwd`` and
        ``cost_rev`` columns are used automatically.  A selected legacy
        cost field remains symmetric while still respecting one-way rules.
        """
        polylines, features = cls.source_polylines(source, feedback, min_length)
        names = {field.name().lower(): field.name() for field in source.fields()}

        def standard_name(field_name):
            base = str(field_name).lower()
            matches = []
            for key, actual in names.items():
                if key == base:
                    matches.append((1, actual))
                elif key.startswith(base + "_") and key[len(base) + 1:].isdigit():
                    matches.append((int(key[len(base) + 1:]), actual))
            return max(matches, default=(0, None))[1]

        def values(field_name, fallback=None, standardized=False, missing=0.0):
            actual = (standard_name(field_name) if standardized
                      else names.get(str(field_name).lower()))
            if not actual:
                return fallback
            index = source.fields().lookupField(actual)
            result = []
            for feature in features:
                raw = feature.attributes()[index]
                try:
                    value = missing if raw is None else float(raw)
                except (TypeError, ValueError):
                    value = missing
                result.append(value)
            return result

        directions = values("dir_code", standardized=True)
        if directions is not None:
            directions = [int(value) if value in (-1.0, 0.0, 1.0) else 0
                          for value in directions]
        if cost_field:
            costs = values(cost_field, missing=math.nan)
            reverse = costs
            cost_names = (cost_field, cost_field)
        elif use_prepared_costs:
            costs = values("cost_fwd", standardized=True, missing=math.nan)
            reverse = values("cost_rev", standardized=True, missing=math.nan)
            cost_names = (standard_name("cost_fwd"), standard_name("cost_rev"))
        else:
            costs = reverse = None
        if costs is not None or reverse is not None:
            cls._refuse_unusable_costs(features, costs, reverse, directions, cost_names)
        graph = graphs.build_node_graph(
            polylines, costs=costs, reverse_costs=reverse,
            directions=directions)
        return graph, polylines, features

    @staticmethod
    def _refuse_unusable_costs(features, costs, reverse, directions, cost_names):
        """Refuse a cost column with NULL, non-numeric, zero or negative values.

        The graph builder used to substitute the segment's length for such a
        value - a length in map units dropped into a column of, say, minutes,
        so a missing 2-minute link became a 1000-"minute" one with no word in
        the log. A cost is only checked in the directions the segment can be
        travelled (a one-way street needs no reverse cost).
        """
        bad_ids, all_ids = set(), set()
        examples = []
        for i, feature in enumerate(features):
            all_ids.add(feature.id())
            direction = directions[i] if directions is not None else 0
            checks = []
            if costs is not None and direction >= 0:
                checks.append((costs[i], cost_names[0]))
            if reverse is not None and direction <= 0:
                checks.append((reverse[i], cost_names[1]))
            for value, name in checks:
                if not (math.isfinite(value) and value > 0.0):
                    bad_ids.add(feature.id())
                    if len(examples) < 3:
                        examples.append(f"feature {feature.id()} ({name})")
                    break
        if bad_ids:
            names = sorted({name for name in cost_names if name})
            raise QgsProcessingException(
                f"{len(bad_ids)} of {len(all_ids)} network features have a NULL, "
                f"non-numeric, zero or negative value in the cost field "
                f"{' / '.join(repr(n) for n in names)} (e.g. {', '.join(examples)}). "
                "PlanX does not guess a cost for them - substituting the segment "
                "length would mix map units into the cost. Fill those values (Field "
                "Calculator) or leave the cost field empty to route by length.")

    @staticmethod
    def source_points(source, target_crs, transform_context):
        """Read a vector source as representative points in ``target_crs``.

        Works for point, line and polygon sources (point-on-surface).
        Returns (xy array (M, 2), features list).
        """
        xform = None
        if target_crs is not None and source.sourceCrs() != target_crs:
            xform = QgsCoordinateTransform(source.sourceCrs(), target_crs, transform_context)
        pts, feats = [], []
        for f in source.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            g = QgsGeometry(g)
            if xform is not None:
                g.transform(xform)
            p = g.pointOnSurface().asPoint()
            pts.append((p.x(), p.y()))
            feats.append(f)
        if not pts:
            raise QgsProcessingException(f"No usable features in '{source.sourceName()}'.")
        return np.asarray(pts, dtype=np.float64), feats

    @staticmethod
    def make_fields(*specs, base=None) -> QgsFields:
        """Build QgsFields from (name, QVariant.type) tuples, optionally
        appended to a copy of ``base`` fields (name collisions get suffix)."""
        fields = QgsFields()
        existing = set()
        if base is not None:
            for fld in base:
                fields.append(QgsField(fld))
                existing.add(fld.name().lower())
        for name, vtype in specs:
            final = name
            i = 1
            while final.lower() in existing:
                i += 1
                final = f"{name}_{i}"
            fields.append(QgsField(final, vtype))
            existing.add(final.lower())
        return fields


DOUBLE = QVariant.Double
INT = QVariant.Int
LONG = QVariant.LongLong
STRING = QVariant.String

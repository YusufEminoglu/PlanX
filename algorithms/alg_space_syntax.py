# -*- coding: utf-8 -*-
"""Space Syntax: segment angular analysis (integration, choice, NACH, NAIN)."""
from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterString,
    QgsWkbTypes,
)

from . import _inputs, _units
from .base import CANCELLED_MESSAGE, DOUBLE, GROUP_CENTRALITY, INT, PlanXAlgorithm
from ..engine import graphs, syntax

#: Above this many segments a global radius is announced as slow: the angular
#: sweep is one pruned Dijkstra per segment, so time grows with n squared.
_SLOW_GLOBAL_SEGMENTS = 5000


class SpaceSyntaxAlgorithm(PlanXAlgorithm):
    GROUP = GROUP_CENTRALITY
    ICON = "tool_spacesyntax.png"
    NETWORK = "NETWORK"
    RADII = "RADII"
    OUTPUT = "OUTPUT"

    def name(self):
        return "spacesyntax"

    def displayName(self):
        return self.tr("Space Syntax (Segment Angular Analysis)")

    def shortHelpString(self):
        return self.tr(
            "Segment angular analysis on road centerlines - the modern space "
            "syntax workflow (Hillier and Iida 2005; Turner 2001), computed "
            "entirely by the embedded engine. No depthmapX, no axial map "
            "needed.\n\n"
            "Each segment-to-segment turn costs angle/90 (straight = 0, right "
            "angle = 1); internal polyline curvature is included. For every "
            "radius the tool reports:\n"
            "- NC / TD / MD: node count, angular total and mean depth\n"
            "- NAIN: normalized angular integration (to-movement potential)\n"
            "- CH and NACH: angular choice and its normalization "
            "(through-movement potential), Hillier, Yang and Turner 2012\n\n"
            "Radii are ground metres along the network ('n' = global), "
            "converted to the layer's own units, so a US-feet layer is "
            "measured in metres too. "
            "Use 400-800 for pedestrian scale, 2000+ for vehicular structure. "
            "Run 'Prepare Network' first so crossing lines share nodes. "
            "Field suffix per radius, e.g. NACH_800, NAIN_n.\n\n"
            "How to read the results\n"
            "- NAIN (integration) = to-movement potential: how easy it is "
            "to arrive at the segment. High NAIN marks the centres where "
            "activity, retail and land value concentrate. NAIN_n = the "
            "city-scale core; NAIN_400/800 = neighbourhood centres.\n"
            "- CH / NACH (choice) = through-movement potential: how often "
            "the segment lies on least-turn routes between all pairs. High "
            "NACH is the foreground grid that carries movement; low NACH "
            "is quiet background fabric. Raw CH is heavy-tailed - map "
            "NACH instead.\n"
            "- Read them together: high NACH + high NAIN = a live high "
            "street; high NACH + low NAIN = a pass-through corridor "
            "(traffic pressure, severance risk); low NACH + high NAIN = a "
            "calm local centre (squares, destinations); both low = "
            "residential background.\n"
            "- Across radii: strong at both 800 and n = a resilient main "
            "street; strong only at n = a car-oriented arterial; strong "
            "only locally = a neighbourhood centre.\n"
            "- NC / TD / MD are diagnostics: MD is the mean angular depth "
            "of the catchment (low = straight, continuous routes), NC is "
            "how much network the radius actually reaches.\n"
            "- The log closes with two whole-map summaries: intelligibility "
            "(r2 of connectivity against the widest-radius NAIN - can a "
            "walker read the whole from what is in sight?) and synergy (r2 "
            "of the smallest against the widest radius - do local centres "
            "sit on the city's through routes?). Computed on segments, so "
            "not comparable with axial-map values in older papers.\n\n"
            "Using the results: style NACH and NAIN with quantile classes "
            "and read the top 5-10% as the structure. Rules of thumb from "
            "the Hillier, Yang and Turner 50-city study: city mean NACH "
            "~0.7-1.1 (grid continuity), max NACH ~1.2-1.6 (foreground "
            "strength). Test a masterplan by rerunning on the proposed "
            "network - a quarter whose NAIN stays low at every radius will "
            "live as an enclave. Include network at least one radius "
            "beyond the study area: edge values are biased low."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.NETWORK, self.tr("Street network (lines, prepared)"),
            [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterString(
            self.RADII, self.tr("Metric radii (comma separated, 'n' = global)"),
            "800, n"))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, self.tr("Segment analysis")))

    def processAlgorithm(self, parameters, context, feedback):
        network = self.parameterAsSource(parameters, self.NETWORK, context)
        if network is None:
            raise QgsProcessingException("No street network layer was given.")
        self.require_projected(network, "Street network")
        radii_text = self.parameterAsString(parameters, self.RADII, context)
        if str(radii_text or "").strip():
            radii = _inputs.parse_number_list(
                radii_text, "Metric radii", "400, 800, n", allow_global=True,
                unit_suffixes=("m",))
        else:
            radii = [None]
        # Radii are typed in ground metres; the segment graph measures in the
        # layer's own units (feet on a state-plane layer, scaled metres on
        # EPSG:3857 away from the equator), so convert each radius once.
        if any(r is not None for r in radii):
            per_metre = _units.GroundUnits(
                network.sourceCrs(), context.transformContext()).scale(network.sourceExtent())
        else:
            per_metre = 1.0
        if abs(per_metre - 1.0) > 0.01:
            feedback.pushInfo(self.tr(
                f"The layer's units are not ground metres here: one metre is "
                f"{per_metre:.4g} layer units, and the radii are converted."))

        polylines, line_feats = self.source_polylines(network)
        seg_graph = graphs.build_segment_graph(polylines)
        feedback.pushInfo(self.tr(f"Segment graph: {seg_graph.n} segments"))
        if seg_graph.n > _SLOW_GLOBAL_SEGMENTS and any(r is None for r in radii):
            feedback.pushWarning(self.tr(
                f"Global radius on {seg_graph.n} segments: the angular sweep grows "
                "with the square of the segment count and can take tens of minutes "
                "(about 30 minutes at 20 000 segments). Consider metric radii only, "
                "or clip the network to the study area plus one radius."))

        specs = [("connectivity", INT)]
        for r in radii:
            lab = syntax.radius_label(r)
            specs += [(f"NC_{lab}", DOUBLE), (f"TD_{lab}", DOUBLE),
                      (f"MD_{lab}", DOUBLE), (f"NAIN_{lab}", DOUBLE),
                      (f"CH_{lab}", DOUBLE), (f"NACH_{lab}", DOUBLE)]
        fields = self.make_fields(*specs, base=network.fields())

        results = []
        for ri, r in enumerate(radii):
            if feedback.isCanceled():
                break
            feedback.pushInfo(self.tr(f"Radius {syntax.radius_label(r)}..."))
            base = 100.0 * ri / len(radii)
            span = 100.0 / len(radii)
            results.append(syntax.segment_angular_analysis(
                seg_graph, radius=None if r is None else r * per_metre,
                cancel=feedback.isCanceled,
                progress=lambda p, b=base, s=span: feedback.setProgress(int(b + s * p))))
            if results[-1].get("cancelled"):
                # The engine stopped part-way: its arrays cover only the origins
                # done so far and must never be written out as a result.
                raise QgsProcessingException(CANCELLED_MESSAGE)

        self.check_cancel(feedback)
        widest = syntax.radius_label(None if any(r is None for r in radii)
                                     else max(radii))
        self._planx_render_field = (f"NACH_{widest}", f"NAIN_{widest}")

        sink, dest = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields,
            QgsWkbTypes.Type.LineString, network.sourceCrs())
        n_src = len(network.fields())
        for s in range(seg_graph.n):
            f = QgsFeature(fields)
            f.setGeometry(QgsGeometry.fromPolylineXY(
                [QgsPointXY(x, y) for x, y in polylines[s]]))
            attrs = list(line_feats[s].attributes())[:n_src]
            attrs.append(int(seg_graph.connectivity[s]))
            for res in results:
                attrs += [float(res["nc"][s]), float(res["td"][s]),
                          float(res["md"][s]), float(res["nain"][s]),
                          float(res["choice"][s]), float(res["nach"][s])]
            f.setAttributes(attrs)
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        if len(results) == len(radii):
            summary = syntax.intelligibility_synergy(
                seg_graph.connectivity, {r: res["nain"] for r, res in zip(radii, results)})

            def fmt(value):
                return "undefined" if value is None else f"{value:.3f}"

            feedback.pushInfo(self.tr(
                f"Intelligibility (r2 of connectivity vs NAIN_"
                f"{syntax.radius_label(summary['global_radius'])}): "
                f"{fmt(summary['intelligibility'])}"))
            if summary["synergy"] is not None or len(radii) > 1:
                feedback.pushInfo(self.tr(
                    f"Synergy (r2 of NAIN_{syntax.radius_label(summary['local_radius'])} vs "
                    f"NAIN_{syntax.radius_label(summary['global_radius'])}): "
                    f"{fmt(summary['synergy'])}"))
        return {self.OUTPUT: dest}

    def createInstance(self):
        return SpaceSyntaxAlgorithm()

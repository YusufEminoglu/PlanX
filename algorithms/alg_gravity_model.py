# -*- coding: utf-8 -*-
"""Gravity Model algorithm wrapper."""
from __future__ import annotations

import math

import numpy as np

from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingOutputBoolean,
    QgsProcessingOutputNumber,
    QgsWkbTypes,
)

from .base import DOUBLE, GROUP_DEMAND, PlanXAlgorithm, STRING
from ..engine import demand, graphs, paths


class GravityModelAlgorithm(PlanXAlgorithm):
    GROUP = GROUP_DEMAND
    ICON = "tool_gravitymodel.png"
    ZONES = "ZONES"
    ZONE_ID = "ZONE_ID"
    PRODUCTION_FIELD = "PRODUCTION_FIELD"
    ATTRACTION_FIELD = "ATTRACTION_FIELD"
    NETWORK = "NETWORK"
    COST_FIELD = "COST_FIELD"
    BETA = "BETA"
    KIND = "KIND"
    MAX_ITER = "MAX_ITER"
    TOL = "TOL"
    TARGET_COST = "TARGET_COST"
    OUTPUT = "OUTPUT"
    LINES = "LINES"
    CONVERGED = "CONVERGED"
    ITERATIONS = "ITERATIONS"
    MAX_ERROR = "MAX_ERROR"
    UNDISTRIBUTED_TRIPS = "UNDISTRIBUTED_TRIPS"

    KINDS = ["Exponential", "Power"]

    def name(self):
        return "gravitymodel"

    def displayName(self):
        return self.tr("Gravity Distribution")

    def shortHelpString(self):
        return self.tr(
            "Screening-quality gravity travel distribution model.\n\n"
            "Runs a doubly constrained Furness/IPF gravity model over zone productions, "
            "attractions, and a travel cost matrix computed over the street network. "
            "Deterrence functions include exponential exp(-beta * cost) and power cost^(-beta).\n\n"
            "Outputs an OD flow table and optional desire lines styled by flow, with the "
            "top 10 flows logged. The log also reports the mean interzonal trip cost "
            "and the share of trips that stay inside their own zone.\n\n"
            "Calibration: give a target mean trip cost (e.g. the mean trip length "
            "of a travel survey, in the network's cost units) and beta is solved "
            "for so that the modelled mean interzonal cost matches it; the beta "
            "parameter is then ignored. 0 = no calibration. Zone pairs with no "
            "network path exchange no trips.\n\n"
            "Warnings, not silence: zones whose productions or attractions are "
            "NULL are counted and left out; trips the model cannot place (a "
            "zone cut off from every attraction) and a balancing run that does "
            "not converge are reported in the log and in the run's outputs "
            "(CONVERGED, ITERATIONS, MAX_ERROR, UNDISTRIBUTED_TRIPS).\n\n"
            "How to read the results\n"
            "- Each flow value is 'trips from i to j' implied by the "
            "land-use pattern and travel costs. Style the desire lines "
            "by flow: the thick bundles are the corridors the land-use "
            "plan is silently ordering from the transport system.\n"
            "- beta is trip-length behaviour: higher beta = people "
            "stay local (short trips dominate), lower beta = distance "
            "barely deters. Calibrate it so the modelled mean trip "
            "cost matches an observed one - or run 2-3 betas and treat "
            "the spread as uncertainty - or let the target mean trip cost "
            "calibrate it.\n"
            "- Doubly constrained means row/column totals are honoured "
            "by construction - the model distributes trips, it never "
            "creates them; watch the log's balancing error to confirm "
            "convergence.\n\n"
            "Using the results: difference two scenario OD tables "
            "(base vs plan) to see which corridors gain and lose - "
            "the transport case for or against a land-use decision; "
            "feed the flows to Mode Split for the sustainable-mode "
            "share; big flows on pairs with poor transit (check "
            "Transit Access) are your priority transit corridors."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.ZONES, self.tr("Zone layer"),
            [QgsProcessing.SourceType.TypeVectorPolygon,
             QgsProcessing.SourceType.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.ZONE_ID, self.tr("Zone ID field"), parentLayerParameterName=self.ZONES))
        self.addParameter(QgsProcessingParameterField(
            self.PRODUCTION_FIELD, self.tr("Productions field"), parentLayerParameterName=self.ZONES,
            type=QgsProcessingParameterField.DataType.Numeric))
        self.addParameter(QgsProcessingParameterField(
            self.ATTRACTION_FIELD, self.tr("Attractions field"), parentLayerParameterName=self.ZONES,
            type=QgsProcessingParameterField.DataType.Numeric))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.NETWORK, self.tr("Street network (lines)"), [QgsProcessing.SourceType.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterField(
            self.COST_FIELD, self.tr("Cost field on network (empty = length)"),
            parentLayerParameterName=self.NETWORK, optional=True,
            type=QgsProcessingParameterField.DataType.Numeric))
        self.addParameter(QgsProcessingParameterNumber(
            self.BETA, self.tr("Deterrence coefficient (beta)"),
            QgsProcessingParameterNumber.Type.Double, defaultValue=0.1, minValue=0.0))
        self.addParameter(QgsProcessingParameterEnum(
            self.KIND, self.tr("Deterrence function type"), self.KINDS,
            defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            self.MAX_ITER, self.tr("Maximum balancing iterations"),
            QgsProcessingParameterNumber.Type.Integer, defaultValue=100, minValue=1))
        self.addParameter(QgsProcessingParameterNumber(
            self.TOL, self.tr("Convergence tolerance"),
            QgsProcessingParameterNumber.Type.Double, defaultValue=1e-4, minValue=1e-12))
        self.addParameter(QgsProcessingParameterNumber(
            self.TARGET_COST, self.tr("Calibrate beta to this mean trip cost (0 = use beta as given)"),
            QgsProcessingParameterNumber.Type.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, self.tr("OD matrix (table)"),
            type=QgsProcessing.SourceType.TypeVector))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.LINES, self.tr("Desire lines"), optional=True,
            createByDefault=False))
        self.addOutput(QgsProcessingOutputBoolean(
            self.CONVERGED, self.tr("Balancing converged")))
        self.addOutput(QgsProcessingOutputNumber(
            self.ITERATIONS, self.tr("Balancing iterations")))
        self.addOutput(QgsProcessingOutputNumber(
            self.MAX_ERROR, self.tr("Final balancing error (trips)")))
        self.addOutput(QgsProcessingOutputNumber(
            self.UNDISTRIBUTED_TRIPS, self.tr("Productions not distributed (trips)")))

    def processAlgorithm(self, parameters, context, feedback):
        zones = self.parameterAsSource(parameters, self.ZONES, context)
        zone_id_f = self.parameterAsString(parameters, self.ZONE_ID, context)
        prod_f = self.parameterAsString(parameters, self.PRODUCTION_FIELD, context)
        attr_f = self.parameterAsString(parameters, self.ATTRACTION_FIELD, context)
        network = self.parameterAsSource(parameters, self.NETWORK, context)
        cost_field = self.parameterAsString(parameters, self.COST_FIELD, context)
        beta = self.parameterAsDouble(parameters, self.BETA, context)
        kind_idx = self.parameterAsEnum(parameters, self.KIND, context)
        kind = "exp" if kind_idx == 0 else "power"
        max_iter = self.parameterAsInt(parameters, self.MAX_ITER, context)
        tol = self.parameterAsDouble(parameters, self.TOL, context)
        target_cost = self.parameterAsDouble(parameters, self.TARGET_COST, context)

        self.require_projected(network, "Street network")
        crs = network.sourceCrs()

        graph, polylines, line_feats = self.network_graph(network, cost_field)
        feedback.pushInfo(self.tr(
            f"Graph: {graph.num_nodes} nodes / {graph.num_edges} edges"))

        o_xy, o_feats = self.source_points(zones, crs, context.transformContext())
        o_nodes = graphs.nearest_nodes(graph, o_xy)

        oid_idx = zones.fields().lookupField(zone_id_f)
        prod_idx = zones.fields().lookupField(prod_f)
        attr_idx = zones.fields().lookupField(attr_f)

        def number(value):
            if value is None:
                return None
            try:
                value = float(value)
            except (TypeError, ValueError):
                return None
            return value if math.isfinite(value) else None

        o_ids = []
        P = []
        A = []
        skipped = 0
        for f in o_feats:
            o_ids.append(str(f.attributes()[oid_idx]))
            p = number(f.attributes()[prod_idx])
            a = number(f.attributes()[attr_idx])
            if p is None or a is None:
                skipped += 1
            P.append(0.0 if p is None else p)
            A.append(0.0 if a is None else a)
        if skipped:
            feedback.pushWarning(self.tr(
                f"{skipped} of {len(o_feats)} zone(s) have a NULL, NaN or non-numeric "
                "production or attraction: the missing value is left out of the model "
                "(no trips to or from it), not estimated."))

        cost_matrix = paths.many_to_many(graph.indptr, graph.adj_node, graph.adj_cost,
                                         graph.num_nodes, o_nodes, cancel=feedback.isCanceled)
        self.check_cancel(feedback)
        cost_matrix = cost_matrix[:, o_nodes]
        n_unreachable = int((~np.isfinite(cost_matrix)).sum())
        if n_unreachable:
            feedback.pushWarning(self.tr(
                f"{n_unreachable} ordered zone pair(s) have no network path and "
                "exchange no trips."))

        P_arr = np.array(P, dtype=np.float64)
        A_arr = np.array(A, dtype=np.float64)
        if target_cost > 0:
            beta, achieved, evaluations, feasible = demand.calibrate_beta(
                P_arr, A_arr, cost_matrix, target_cost, kind, max_iter, tol)
            if feasible:
                feedback.pushInfo(self.tr(
                    f"Calibrated beta = {beta:.6g} ({evaluations} model runs): mean "
                    f"interzonal cost {achieved:.4g} against the target {target_cost:g}."))
            else:
                feedback.pushWarning(self.tr(
                    f"No beta reproduces a mean trip cost of {target_cost:g}: the "
                    f"closest reachable mean is {achieved:.4g} (beta = {beta:.6g}). "
                    "Check that the target is in the network's cost units."))

        self.check_cancel(feedback)
        gravity_result = demand.gravity(
            P_arr, A_arr, cost_matrix, beta, kind, max_iter, tol
        )
        T, iterations, error = gravity_result[0], gravity_result[1], gravity_result[2]
        T = np.nan_to_num(np.asarray(T, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
        error = float(error)
        converged = bool(gravity_result[3]) if len(gravity_result) > 3 else (
            math.isfinite(error) and error < tol)

        feedback.pushInfo(self.tr(
            f"Gravity balancing: {iterations} iterations, max error: {error:.6f}"))
        # Productions the model could not place anywhere: a zone whose only
        # reachable destinations attract nothing keeps its trips off the table.
        produced = float(P_arr.sum())
        row_gap = np.maximum(P_arr - T.sum(axis=1), 0.0)
        undistributed = float(row_gap.sum())
        stranded = int((row_gap > max(tol, 1e-9 * max(produced, 1.0))).sum())
        if undistributed > max(tol, 1e-6 * max(produced, 1.0)):
            feedback.pushWarning(self.tr(
                f"{undistributed:,.1f} of {produced:,.1f} trips ({undistributed / produced:.1%}) "
                f"were not distributed: {stranded} zone(s) cannot reach enough "
                "attractions over the network (island zones or zero attractions). "
                "Connect the network or check the zone inputs; the OD table covers "
                "only the distributed trips."))
        if not converged:
            feedback.pushWarning(self.tr(
                f"The gravity balancing did not converge: after {iterations} iterations "
                f"the row/column totals are still off by up to {error:.4g} trips "
                f"(tolerance {tol:g}). Raise the iteration limit, or check for island "
                "zones and zero productions/attractions; the flows are not balanced."))
        total_trips = float(T.sum())
        if total_trips > 0:
            intrazonal = float(np.trace(T)) / total_trips
            feedback.pushInfo(self.tr(
                f"Mean interzonal trip cost {demand.mean_trip_cost(T, cost_matrix):.4g}; "
                f"intrazonal share {intrazonal:.1%} (not written to the OD table)."))
            if intrazonal > 0.5:
                feedback.pushWarning(self.tr(
                    "More than half of all trips stay inside their own zone: beta is "
                    "probably too large for the cost units (a beta of 0.1 suits costs "
                    "in minutes, not metres). Calibrate it with a target mean trip cost."))

        fields = self.make_fields(
            ("origin_id", STRING),
            ("dest_id", STRING),
            ("cost", DOUBLE),
            ("flow", DOUBLE)
        )

        sink, dest_matrix = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields,
            QgsWkbTypes.Type.NoGeometry, crs)

        line_sink = line_dest = None
        if parameters.get(self.LINES) is not None:
            line_sink, line_dest = self.parameterAsSink(
                parameters, self.LINES, context, fields,
                QgsWkbTypes.Type.LineString, crs)

        N = len(o_ids)
        flat_flows = []
        for i in range(N):
            if feedback.isCanceled():
                break
            feedback.setProgress(int(100.0 * i / max(1, N)))
            for j in range(N):
                if i == j:
                    continue
                flow_val = float(T[i, j])
                cost_val = float(cost_matrix[i, j])
                flat_flows.append((flow_val, o_ids[i], o_ids[j], cost_val, i, j))

                if flow_val <= 0.0:
                    continue

                attrs = [o_ids[i], o_ids[j], cost_val, flow_val]
                f = QgsFeature(fields)
                f.setAttributes(attrs)
                sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

                if line_sink is not None:
                    lf = QgsFeature(fields)
                    lf.setAttributes(attrs)
                    lf.setGeometry(QgsGeometry.fromPolylineXY([
                        QgsPointXY(*o_xy[i]), QgsPointXY(*o_xy[j])
                    ]))
                    line_sink.addFeature(lf, QgsFeatureSink.Flag.FastInsert)

        self.check_cancel(feedback)
        flat_flows.sort(key=lambda x: x[0], reverse=True)
        feedback.pushInfo(self.tr("Top 10 travel demand flows:"))
        for rank, (flow, o_id, d_id, c, _, _) in enumerate(flat_flows[:10], 1):
            feedback.pushInfo(self.tr(f"  {rank}. {o_id} -> {d_id}: flow={flow:.2f}, cost={c:.2f}"))

        results = {self.OUTPUT: dest_matrix, self.CONVERGED: converged,
                   self.ITERATIONS: int(iterations), self.MAX_ERROR: error,
                   self.UNDISTRIBUTED_TRIPS: undistributed}
        if line_dest is not None:
            results[self.LINES] = line_dest
        return results

    def createInstance(self):
        return GravityModelAlgorithm()

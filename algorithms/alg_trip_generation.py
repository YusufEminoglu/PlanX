# -*- coding: utf-8 -*-
"""Trip Generation algorithm wrapper."""
from __future__ import annotations

import math

import numpy as np

from qgis.core import (
    NULL,
    QgsFeature,
    QgsFeatureSink,
    QgsProcessing,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
)

from .base import DOUBLE, GROUP_DEMAND, PlanXAlgorithm
from ..engine import demand


def _number(value):
    """``value`` as a finite float, or None for NULL / NaN / text."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class TripGenerationAlgorithm(PlanXAlgorithm):
    GROUP = GROUP_DEMAND
    ICON = "tool_tripgeneration.png"
    ZONES = "ZONES"
    POP_FIELD = "POP_FIELD"
    JOBS_FIELD = "JOBS_FIELD"
    P_RATE = "P_RATE"
    A_RATE = "A_RATE"
    OUTPUT = "OUTPUT"

    def name(self):
        return "tripgeneration"

    def displayName(self):
        return self.tr("Trip Generation")

    def shortHelpString(self):
        return self.tr(
            "Screening-quality trip generation model.\n\n"
            "Calculates trip productions (P) and attractions (A) for each zone "
            "based on zone population, employment, and production/attraction rates.\n\n"
            "Outputs a summary table containing original attributes and the computed productions "
            "and attractions.\n\n"
            "How to read the results\n"
            "- productions = trips a zone's residents send out; "
            "attractions = trips its jobs pull in. The P/A balance per "
            "zone is the land-use diagnosis: P >> A = dormitory "
            "district (out-commuting), A >> P = employment core "
            "(in-commuting) - both mean traffic across the boundary "
            "between them.\n"
            "- Totals are linear in the rates you typed: the MAP "
            "(which zones dominate) is robust, the absolute trip "
            "numbers are only as good as the rates - calibrate them "
            "against a survey or count before quoting totals.\n"
            "- ZoneP and A totals need not match; the gravity step "
            "rescales attractions - large imbalance is a signal about "
            "your study-area boundary (jobs or homes outside it).\n\n"
            "Using the results: this is step 1 of the classic "
            "four-step chain - feed the table into Gravity "
            "Distribution; test a land-use scenario (new housing area, "
            "relocated jobs) by editing pop/jobs and re-chaining; the "
            "P/A imbalance map alone is often enough to argue for "
            "mixed-use rebalancing."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.ZONES, self.tr("Zone layer"),
            [QgsProcessing.SourceType.TypeVectorPolygon,
             QgsProcessing.SourceType.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.POP_FIELD, self.tr("Population field"), parentLayerParameterName=self.ZONES,
            type=QgsProcessingParameterField.DataType.Numeric))
        self.addParameter(QgsProcessingParameterField(
            self.JOBS_FIELD, self.tr("Jobs field"), parentLayerParameterName=self.ZONES,
            type=QgsProcessingParameterField.DataType.Numeric))
        self.addParameter(QgsProcessingParameterNumber(
            self.P_RATE, self.tr("Production rate (trips per capita)"),
            QgsProcessingParameterNumber.Type.Double, defaultValue=1.5, minValue=0.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.A_RATE, self.tr("Attraction rate (trips per job)"),
            QgsProcessingParameterNumber.Type.Double, defaultValue=2.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, self.tr("Trip generation table")))

    def processAlgorithm(self, parameters, context, feedback):
        zones = self.parameterAsSource(parameters, self.ZONES, context)
        pop_field = self.parameterAsString(parameters, self.POP_FIELD, context)
        jobs_field = self.parameterAsString(parameters, self.JOBS_FIELD, context)
        p_rate = self.parameterAsDouble(parameters, self.P_RATE, context)
        a_rate = self.parameterAsDouble(parameters, self.A_RATE, context)

        pop_idx = zones.fields().lookupField(pop_field)
        jobs_idx = zones.fields().lookupField(jobs_field)

        out_fields = self.make_fields(
            ("production", DOUBLE),
            ("attraction", DOUBLE),
            base=zones.fields()
        )

        # The zone geometry is kept: Gravity Distribution reads zone positions
        # from this very layer, and a NoGeometry table broke the documented
        # Trip Generation -> Gravity chain ("No usable features").
        sink, dest = self.parameterAsSink(
            parameters, self.OUTPUT, context, out_fields,
            zones.wkbType(), zones.sourceCrs())

        n_base = len(zones.fields())
        missing_pop = missing_jobs = 0
        total_p = total_a = 0.0
        for f in zones.getFeatures():
            if feedback.isCanceled():
                break
            pop = _number(f.attributes()[pop_idx])
            jobs = _number(f.attributes()[jobs_idx])
            missing_pop += pop is None
            missing_jobs += jobs is None
            # A zone with no population figure gets no production figure - NULL,
            # not 0 (which reads as "nobody lives here") and not NaN.
            P, A = demand.trip_generation(
                np.array([0.0 if pop is None else pop]),
                np.array([0.0 if jobs is None else jobs]), p_rate, a_rate)
            prod = NULL if pop is None else round(float(P[0]), 2)
            attr = NULL if jobs is None else round(float(A[0]), 2)
            total_p += 0.0 if pop is None else float(P[0])
            total_a += 0.0 if jobs is None else float(A[0])
            out_feat = QgsFeature(out_fields)
            out_feat.setGeometry(f.geometry())
            out_feat.setAttributes(list(f.attributes())[:n_base] + [prod, attr])
            sink.addFeature(out_feat, QgsFeatureSink.Flag.FastInsert)

        if missing_pop or missing_jobs:
            feedback.pushWarning(self.tr(
                f"{missing_pop} zone(s) have a NULL, NaN or non-numeric population "
                f"and {missing_jobs} a missing jobs value: those productions / "
                "attractions are left NULL (missing), not counted as zero. Fill "
                "the inputs to include them."))
        feedback.pushInfo(self.tr(
            f"Total productions {total_p:,.0f}; total attractions {total_a:,.0f}."))
        return {self.OUTPUT: dest}

    def createInstance(self):
        return TripGenerationAlgorithm()

# -*- coding: utf-8 -*-
"""PlanX output contracts on a live QGIS runtime.

Run it with a QGIS launcher, not with a bare Python::

    C:/OSGeo4W/bin/python-qgis-ltr.bat planx/tests/test_outputs_qgis.py
    C:/OSGeo4W/bin/python-qgis.bat     planx/tests/test_outputs_qgis.py

The runtime matrix proves every tool *runs*. This suite proves what a run
promises the person reading its output, on small hand-made fixtures whose right
answer is known before the tool is called:

- input attributes (NULL included) survive into every output type;
- Trip Generation feeds Gravity Distribution, and NULL/NaN inputs are counted,
  not turned into zeros or NaN rows;
- a NULL or zero network cost is refused, never replaced by the edge length;
- a cancelled run raises instead of returning a half-computed layer;
- radii and breaks typed in metres mean metres on a US-feet CRS;
- an unparsable number gives a plain message, not a Python error;
- the default legend paints "good" fields good and keeps the low class visible,
  space syntax and service areas are styled, aliases are readable;
- every tool carries search tags ("integration" finds space syntax);
- a raster-sampling tool does not provoke GDAL access-window errors.

Each check prints ``PASS``/``FAIL`` with the measured values; the process exits
non-zero if any check fails. No network access, no files outside a temporary
directory.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
import traceback
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONUTF8", "1")

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PLUGIN_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import qgis  # noqa: E402

_QGIS_PLUGINS = Path(qgis.__file__).resolve().parent.parent / "plugins"
if _QGIS_PLUGINS.is_dir() and str(_QGIS_PLUGINS) not in sys.path:
    sys.path.insert(0, str(_QGIS_PLUGINS))

from qgis.core import (  # noqa: E402
    NULL,
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  | {detail}" if detail else ""), flush=True)


class Feedback(QgsProcessingFeedback):
    """Collects warnings and errors; can cancel itself up front."""

    def __init__(self, cancel=False):
        super().__init__()
        self.warnings, self.errors, self.infos = [], [], []
        if cancel:
            self.cancel()

    def pushWarning(self, text):  # noqa: N802 - QGIS API
        self.warnings.append(str(text))
        super().pushWarning(text)

    def reportError(self, text, fatal=False):  # noqa: N802 - QGIS API
        self.errors.append(str(text))
        super().reportError(text, fatal)

    def pushInfo(self, text):  # noqa: N802 - QGIS API
        self.infos.append(str(text))
        super().pushInfo(text)


def _is_null(value):
    return value is None or value == NULL or (hasattr(value, "isNull") and value.isNull())


def lines(crs, segs, fields="name:string&field=lanes:integer&field=cost:double",
          attrs=None, origin=(0.0, 0.0), scale=1.0):
    layer = QgsVectorLayer(f"LineString?crs={crs}&field={fields}", "net", "memory")
    feats = []
    for i, seg in enumerate(segs):
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY(
            [QgsPointXY(origin[0] + x * scale, origin[1] + y * scale) for x, y in seg]))
        f.setAttributes(attrs[i] if attrs else [f"s{i}", NULL if i == 1 else i, float(10 + i)])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    layer.updateExtents()
    return layer


def points(crs, xys, fields="pid:string&field=pop:double", attrs=None, name="pts"):
    layer = QgsVectorLayer(f"Point?crs={crs}&field={fields}", name, "memory")
    feats = []
    for i, (x, y) in enumerate(xys):
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f.setAttributes(attrs[i] if attrs else [f"p{i}", NULL if i == 1 else 100.0 * (i + 1)])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    layer.updateExtents()
    return layer


#: A plus-shaped grid of 10 m segments: a 3 x 3 block lattice, 24 segments.
GRID = []
for _i in range(4):
    for _j in range(3):
        GRID.append([(_i * 10, _j * 10), (_i * 10, _j * 10 + 10)])
        GRID.append([(_j * 10, _i * 10), (_j * 10 + 10, _i * 10)])
T_SEGS = [[(0, 0), (10, 0)], [(10, 0), (20, 0)], [(20, 0), (30, 0)], [(10, 0), (10, 10)]]


def run(alg, params, feedback=None):
    import processing
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    return processing.run(alg, params, feedback=feedback or Feedback(), context=ctx)


def run_error(alg, params, feedback=None):
    """Run expecting failure; returns (raised, message text)."""
    fb = feedback or Feedback()
    try:
        run(alg, params, fb)
    except QgsProcessingException as exc:
        return True, " | ".join(fb.errors + [str(exc)])
    except Exception as exc:  # noqa: BLE001 - a raw Python error is itself the finding
        return False, f"raw {type(exc).__name__}: {exc}"
    return False, "no error raised; " + " | ".join(fb.warnings)


def _write_gtfs(path, stops_lonlat):
    text = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" + "".join(
            f"S{i},Stop {i},{lat:.7f},{lon:.7f}\n" for i, (lon, lat) in enumerate(stops_lonlat)),
        "routes.txt": "route_id,route_short_name,route_long_name,route_type\nR1,1,Line 1,3\n",
        "trips.txt": "route_id,service_id,trip_id\nR1,WK,T1\nR1,WK,T2\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + "".join(
            f"{t},08:{30 + k * 10 + i:02d}:00,08:{30 + k * 10 + i:02d}:00,S{i},{i + 1}\n"
            for k, t in enumerate(("T1", "T2")) for i in range(len(stops_lonlat))),
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
                        "start_date,end_date\nWK,1,1,1,1,1,0,0,20260101,20261231\n",
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in text.items():
            archive.writestr(name, body)


def _write_night_gtfs(path, stops_lonlat):
    """Weekday feed: two day trips, a night trip of the same service at
    25:10-25:20, and a generic node (location_type 3) with no coordinates,
    which GTFS allows."""
    stops = "".join(f"S{i},Stop {i},{lat:.7f},{lon:.7f},0\n"
                    for i, (lon, lat) in enumerate(stops_lonlat))
    text = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type\n" + stops
                     + "G1,Generic node,,,3\n",
        "routes.txt": "route_id,route_short_name,route_long_name,route_type\nR1,1,Line 1,3\n",
        "trips.txt": "route_id,service_id,trip_id\nR1,WK,T1\nR1,WK,T2\nR1,WK,NT\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                          "T1,08:30:00,08:30:00,S0,1\nT1,08:40:00,08:40:00,S1,2\n"
                          "T2,09:00:00,09:00:00,S0,1\nT2,09:10:00,09:10:00,S1,2\n"
                          "NT,25:10:00,25:10:00,S0,1\nNT,25:20:00,25:20:00,S1,2\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
                        "start_date,end_date\nWK,1,1,1,1,1,0,0,20260101,20261231\n",
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in text.items():
            archive.writestr(name, body)


def test_gtfs_overnight_and_unplaced_stops(tmp):
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform
    x0, y0 = 500000.0, 4540000.0
    xf = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:32635"),
                                QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
    stops = [xf.transform(QgsPointXY(x0, y0)), xf.transform(QgsPointXY(x0 + 60, y0 + 60))]
    feed = os.path.join(tmp, "night_feed.zip")
    _write_night_gtfs(feed, [(p.x(), p.y()) for p in stops])

    # Saturday 2026-03-07 00:00-02:00: Friday's 25:10 trip runs at 01:10.
    fb = Feedback()
    try:
        res = run("planx:transitfrequency", {
            "FILE": feed, "DAY": "20260307", "START": 0.0, "END": 2.0,
            "OUT_STOPS": "memory:", "OUT_ROUTES": "memory:"}, fb)
        deps = {f["stop_id"]: f["departures"] for f in res["OUT_STOPS"].getFeatures()}
        detail = f"departures={deps}; warnings={fb.warnings}"
        ok = deps.get("S0") == 1 and deps.get("S1") == 0
    except QgsProcessingException as exc:
        ok, detail = False, f"raised: {exc}"
    check("transit frequency: Friday's 25:10 night trip counts at 01:10 on Saturday", ok, detail)

    fb = Feedback()
    res = run("planx:gtfsimport", {"FILE": feed, "DAY": "20260306",
                                   "OUT_STOPS": "memory:", "OUT_ROUTES": "memory:"}, fb)
    layer = res["OUT_STOPS"]
    layer.updateExtents()
    ext = layer.extent()
    geoms = {f["stop_id"]: f.geometry() for f in layer.getFeatures()}
    unplaced = geoms.get("G1")
    finite = all(math.isfinite(v) for v in (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum()))
    check("GTFS import: a stop without coordinates is written with no geometry; the extent stays finite",
          layer.featureCount() == 3 and finite and (unplaced is None or unplaced.isNull()),
          f"extent={ext.toString()}; G1={unplaced.asWkt() if unplaced is not None else None}")
    deps = {f["stop_id"]: f["departures"] for f in layer.getFeatures()}
    check("GTFS import: counts the day's own night trip once and reports stops without coordinates",
          deps.get("S0") == 3 and any("no coordinates" in m for m in fb.infos), f"departures={deps}")

    gnet = lines("EPSG:32635", GRID, origin=(x0, y0), scale=20.0)
    origins = points("EPSG:32635", [(x0 + 5, y0 + 5)])
    demand = points("EPSG:32635", [(x0 + 55, y0 + 55)])
    fb = Feedback()
    try:
        res = run("planx:transitaccess", {
            "FILE": feed, "DAY": "20260302", "DEPARTURE": 8.4, "NETWORK": gnet,
            "ORIGINS": origins, "DEMAND": demand, "OUT_DEMAND": "memory:"}, fb)
        ok, detail = res["OUT_DEMAND"].featureCount() == 1, ""
    except Exception as exc:  # noqa: BLE001 - a raw Python error is the finding
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    check("transit access runs on a feed with a stop that has no coordinates", ok, detail)


class _AddsLayerMidRun(Feedback):
    """Adds an unrelated layer to the project the first time the tool logs,
    as a user (or another tool) does while a long run is going."""

    def __init__(self, layer):
        super().__init__()
        self.layer = layer

    def pushInfo(self, text):  # noqa: N802 - QGIS API
        if self.layer is not None:
            QgsProject.instance().addMapLayer(self.layer)
            self.layer = None
        super().pushInfo(text)


def test_unrelated_layer_untouched(tmp):
    feed = os.path.join(tmp, "plain_feed.zip")
    _write_gtfs(feed, [(29.0, 41.0), (29.001, 41.001)])
    user = points("EPSG:32635", [(0, 0), (10, 0), (20, 0)], fields="cost:double&field=risk_index:double",
                  attrs=[[1.0, 0.1], [2.0, 0.5], [3.0, 0.9]], name="user layer")
    user.setFieldAlias(0, "My cost label")
    renderer_before = user.renderer().type()
    fb = _AddsLayerMidRun(user)
    run("planx:gtfsimport", {"FILE": feed, "DAY": "20260302", "OUT_STOPS": "memory:", "OUT_ROUTES": "memory:"}, fb)
    added = fb.layer is None
    tagged = user.customProperty("planx/algorithm_id")
    alias = user.attributeAlias(0)
    renderer_after = user.renderer().type()
    QgsProject.instance().removeMapLayer(user.id())
    check("a layer added to the project during a run keeps its aliases, style and no PlanX provenance",
          added and not tagged and alias == "My cost label" and renderer_after == renderer_before,
          f"added={added}; provenance={tagged!r}; alias={alias!r}; renderer {renderer_before}->{renderer_after}")


# --------------------------------------------------------------------------- #
def test_attributes_preserved():
    """Input attributes, NULL included, reach every output type (kills M3)."""
    net = lines("EPSG:32635", T_SEGS)
    out = run("planx:spacesyntax", {"NETWORK": net, "RADII": "15, n", "OUTPUT": "memory:"})["OUTPUT"]
    feats = list(out.getFeatures())
    names = [f["name"] for f in feats]
    lanes = [f["lanes"] for f in feats]
    check("space syntax (lines) keeps input attributes and NULL",
          names == ["s0", "s1", "s2", "s3"] and _is_null(lanes[1]) and lanes[3] == 3,
          f"names={names} lanes={lanes}")

    grid = lines("EPSG:32635", GRID)
    fac = points("EPSG:32635", [(0, 0), (30, 30)])
    res = run("planx:serviceareas", {"NETWORK": grid, "FACILITIES": fac, "BREAKS": "15, 30",
                                     "EDGES": "memory:", "AREAS": "memory:",
                                     "CIRCLES": "memory:", "SUMMARY": "memory:"})
    edges = list(res["EDGES"].getFeatures())
    kept = {f["name"] for f in edges if f["name"]}
    nulls = sum(1 for f in edges if f["name"] == "s1" and _is_null(f["lanes"]))
    check("service areas (trimmed lines) keep network attributes and NULL",
          len(edges) > 0 and kept <= {f"s{i}" for i in range(len(GRID))} and len(kept) > 3
          and nulls >= 1, f"{len(edges)} pieces, names {sorted(kept)[:5]}..., s1 NULL lanes rows={nulls}")

    origins = points("EPSG:32635", [(5, 0), (25, 30), (15, 10)])
    amen = points("EPSG:32635", [(30, 0)], name="primary_schools_and_colleges")
    res = run("planx:accessscore", {"ORIGINS": origins, "NETWORK": grid, "AMENITIES": [amen],
                                    "OUTPUT": "memory:"})
    o = list(res["OUTPUT"].getFeatures())
    check("access score (points) keeps origin attributes and NULL",
          [f["pid"] for f in o] == ["p0", "p1", "p2"] and _is_null(o[1]["pop"]) and o[2]["pop"] == 300.0,
          f"pids={[f['pid'] for f in o]} pop={[f['pop'] for f in o]}")

    zones = _zones([(1000.0, 10.0), (500.0, 20.0)])
    res = run("planx:tripgeneration", {"ZONES": zones, "POP_FIELD": "pop", "JOBS_FIELD": "jobs",
                                       "P_RATE": 2.0, "A_RATE": 1.0, "OUTPUT": "memory:"})
    t = list(res["OUTPUT"].getFeatures())
    check("trip generation (polygons) keeps zone attributes and geometry",
          [f["zid"] for f in t] == ["z0", "z1"]
          and QgsWkbTypes.geometryType(res["OUTPUT"].wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry
          and all(not f.geometry().isEmpty() for f in t),
          f"zids={[f['zid'] for f in t]} wkb={QgsWkbTypes.displayString(res['OUTPUT'].wkbType())}")


def _zones(values):
    z = QgsVectorLayer("Polygon?crs=EPSG:32635&field=zid:string&field=pop:double&field=jobs:double",
                       "zones", "memory")
    feats = []
    for i, (pop, jobs) in enumerate(values):
        f = QgsFeature(z.fields())
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(i * 100, 0, i * 100 + 90, 90)))
        f.setAttributes([f"z{i}", pop, jobs])
        feats.append(f)
    z.dataProvider().addFeatures(feats)
    z.updateExtents()
    return z


def test_trip_chain():
    zones = _zones([(1000.0, 10.0), (NULL, 500.0), (float("nan"), 100.0)])
    fb = Feedback()
    t = run("planx:tripgeneration", {"ZONES": zones, "POP_FIELD": "pop", "JOBS_FIELD": "jobs",
                                     "P_RATE": 2.0, "A_RATE": 1.0, "OUTPUT": "memory:"}, fb)["OUTPUT"]
    rows = {f["zid"]: f for f in t.getFeatures()}
    prod = [rows[k]["production"] for k in ("z0", "z1", "z2")]
    attr = [rows[k]["attraction"] for k in ("z0", "z1", "z2")]
    no_nan = not any(isinstance(v, float) and math.isnan(v) for v in prod + attr)
    check("trip generation: NULL/NaN population is not turned into 0 or NaN trips",
          prod[0] == 2000.0 and _is_null(prod[1]) and _is_null(prod[2]) and attr[1] == 500.0 and no_nan,
          f"production={prod} attraction={attr}")
    check("trip generation: skipped inputs are counted in a warning",
          any("2" in w and ("NULL" in w or "missing" in w.lower()) for w in fb.warnings),
          f"warnings={fb.warnings}")
    net = lines("EPSG:32635", [[(45, 45), (145, 45)], [(145, 45), (245, 45)]],
                attrs=[["a", 1, 1.0], ["b", 1, 1.0]])
    try:
        fb2 = Feedback()
        r = run("planx:gravitymodel", {"ZONES": t, "ZONE_ID": "zid", "PRODUCTION_FIELD": "production",
                                       "ATTRACTION_FIELD": "attraction", "NETWORK": net, "BETA": 0.01,
                                       "OUTPUT": "memory:"}, fb2)
        flows = sum(f["flow"] for f in r["OUTPUT"].getFeatures())
        check("trip generation -> gravity distribution chain runs", flows > 0,
              f"total interzonal flow {flows:.1f}")
    except Exception as exc:  # noqa: BLE001
        check("trip generation -> gravity distribution chain runs", False, str(exc).splitlines()[-1][:200])


def test_gravity_warns():
    """An island zone cannot receive its trips: say so in the log and the outputs."""
    # zone 2 sits on a separate network component and attracts nothing, so its
    # 100 productions have nowhere to go
    zones = _zones([(100.0, 100.0), (100.0, 100.0), (100.0, 0.0)])
    net = lines("EPSG:32635", [[(45, 45), (145, 45)], [(240, 45), (250, 45)]],
                attrs=[["a", 1, 1.0], ["b", 1, 1.0]])
    fb = Feedback()
    r = run("planx:gravitymodel", {"ZONES": zones, "ZONE_ID": "zid", "PRODUCTION_FIELD": "pop",
                                   "ATTRACTION_FIELD": "jobs", "NETWORK": net, "BETA": 0.01,
                                   "OUTPUT": "memory:"}, fb)
    loud = [w for w in fb.warnings if "not distributed" in w.lower() or "converge" in w.lower()]
    check("gravity: undistributable trips / non-convergence is a warning",
          bool(loud), f"warnings={fb.warnings}")
    check("gravity: result report carries convergence and undistributed trips",
          "CONVERGED" in r and "UNDISTRIBUTED_TRIPS" in r and r.get("CONVERGED") is False
          and float(r.get("UNDISTRIBUTED_TRIPS", 0)) > 0,
          f"outputs={sorted(k for k in r if k != 'OUTPUT')} "
          f"converged={r.get('CONVERGED')} undistributed={r.get('UNDISTRIBUTED_TRIPS')}")


def test_null_cost():
    from planx.algorithms.base import PlanXAlgorithm
    for label, bad in (("NULL", NULL), ("zero", 0.0)):
        net = lines("EPSG:32635", [[(0, 0), (1000, 0)], [(1000, 0), (2000, 0)]],
                    attrs=[["a", 1, 2.0], ["b", 1, bad]])
        try:
            g, _, _ = PlanXAlgorithm.network_graph(net, cost_field="cost")
            check(f"{label} cost is refused, not replaced by the edge length", False,
                  f"edge costs {g.edge_cost.tolist()}")
        except QgsProcessingException as exc:
            text = str(exc)
            check(f"{label} cost is refused, not replaced by the edge length",
                  "1 of 2" in text and "cost" in text, text[:160])
    fac = points("EPSG:32635", [(0, 0)])
    net = lines("EPSG:32635", [[(0, 0), (1000, 0)], [(1000, 0), (2000, 0)]],
                attrs=[["a", 1, 2.0], ["b", 1, NULL]])
    raised, text = run_error("planx:serviceareas", {
        "NETWORK": net, "FACILITIES": fac, "COST_FIELD": "cost", "BREAKS": "5",
        "EDGES": "memory:", "AREAS": "memory:", "CIRCLES": "memory:", "SUMMARY": "memory:"})
    check("service areas with a NULL cost field fails with a count", raised and "1 of 2" in text, text[:200])


def test_cancel_raises(tmp):
    grid = lines("EPSG:32635", GRID)
    raised, text = run_error("planx:spacesyntax", {"NETWORK": grid, "RADII": "n", "OUTPUT": "memory:"},
                             Feedback(cancel=True))
    check("cancel raises: space syntax", raised, text[:160])

    zones = _zones([(100.0, 100.0), (100.0, 100.0)])
    net = lines("EPSG:32635", [[(45, 45), (145, 45)]], attrs=[["a", 1, 1.0]])
    raised, text = run_error("planx:gravitymodel", {
        "ZONES": zones, "ZONE_ID": "zid", "PRODUCTION_FIELD": "pop", "ATTRACTION_FIELD": "jobs",
        "NETWORK": net, "BETA": 0.01, "OUTPUT": "memory:"}, Feedback(cancel=True))
    check("cancel raises: gravity distribution", raised, text[:160])

    # PTAL on a small real-latitude grid (UTM 35N near 41 N) with a two-stop feed
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform
    x0, y0 = 500000.0, 4540000.0
    gnet = lines("EPSG:32635", GRID, origin=(x0, y0), scale=20.0)
    origins = points("EPSG:32635", [(x0 + 10, y0 + 10), (x0 + 50, y0 + 50)])
    xf = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:32635"),
                                QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
    stops = [xf.transform(QgsPointXY(x0, y0)), xf.transform(QgsPointXY(x0 + 60, y0 + 60))]
    feed = os.path.join(tmp, "feed.zip")
    _write_gtfs(feed, [(p.x(), p.y()) for p in stops])
    params = {"FILE": feed, "DAY": "20260302", "WINDOW_START": 8.0, "WINDOW_END": 9.5,
              "NETWORK": gnet, "ORIGINS": origins, "OUTPUT": "memory:"}
    ok_run = run("planx:ptal", params)["OUTPUT"].featureCount() == 2
    raised, text = run_error("planx:ptal", dict(params), Feedback(cancel=True))
    check("cancel raises: PTAL", ok_run and raised, f"uncancelled run ok={ok_run}; {text[:160]}")

    fac = points("EPSG:32635", [(0, 0)])
    raised, text = run_error("planx:serviceareas", {
        "NETWORK": grid, "FACILITIES": fac, "BREAKS": "15", "COMBINE": 1, "EDGES": "memory:",
        "AREAS": "memory:", "CIRCLES": "memory:", "SUMMARY": "memory:"}, Feedback(cancel=True))
    check("cancel raises: service areas", raised, text[:160])

    # networkcentrality has no cancel check of its own: the base-class guard
    # is what turns its cancelled engine sweep into a failure
    raised, text = run_error("planx:networkcentrality", {
        "NETWORK": grid, "NODES": "memory:", "EDGES": "memory:"}, Feedback(cancel=True))
    check("cancel raises: any tool with an isCanceled loop (network centrality, base guard)",
          raised, text[:160])


def test_feet_crs():
    """EPSG:2263 is US survey feet: typed metres must still mean metres."""
    ft = 1200.0 / 3937.0          # metres per US survey foot
    m_origin = (585000.0, 4510000.0)          # UTM 18N, New York
    f_origin = (990000.0, 200000.0)           # NY Long Island state plane, feet
    met = lines("EPSG:32618", GRID, origin=m_origin)
    fet = lines("EPSG:2263", GRID, origin=f_origin, scale=1.0 / ft)
    a = run("planx:spacesyntax", {"NETWORK": met, "RADII": "25, n", "OUTPUT": "memory:"})["OUTPUT"]
    b = run("planx:spacesyntax", {"NETWORK": fet, "RADII": "25, n", "OUTPUT": "memory:"})["OUTPUT"]
    nc_m = [f["NC_25"] for f in a.getFeatures()]
    nc_f = [f["NC_25"] for f in b.getFeatures()]
    check("space syntax radius 25 m on a feet CRS reaches the same segments as on UTM",
          nc_m == nc_f and max(nc_m) > 1, f"metres {nc_m[:8]} feet {nc_f[:8]}")

    fac = points("EPSG:2263", [f_origin])
    one = lines("EPSG:2263", [[(0, 0), (3000, 0)]], attrs=[["x", 1, NULL]], origin=f_origin)
    r = run("planx:serviceareas", {"NETWORK": one, "FACILITIES": fac, "BREAKS": "400",
                                   "EDGES": "memory:", "AREAS": "memory:", "CIRCLES": "memory:",
                                   "SUMMARY": "memory:"})
    e = list(r["EDGES"].getFeatures())
    reach_ft = e[0].geometry().length() if e else 0.0
    len_m = e[0]["len_m"] if e else None
    band = e[0]["band"] if e else None
    check("service area break 400 on a feet CRS reaches 400 m (1312 ft)",
          e and abs(reach_ft * ft - 400.0) < 2.0 and abs(len_m - 400.0) < 2.0 and band == 400.0,
          f"reached {reach_ft:.0f} ft = {reach_ft * ft:.1f} m, len_m={len_m}, band={band}")
    geo = lines("EPSG:4326", T_SEGS, scale=0.0001)
    raised, text = run_error("planx:spacesyntax", {"NETWORK": geo, "RADII": "n", "OUTPUT": "memory:"})
    check("geographic CRS keeps its clear refusal", raised and "geographic" in text, text[:120])


def test_friendly_errors():
    net = lines("EPSG:32635", T_SEGS)
    for text_in in ("ten minutes", "400, abc"):
        raised, text = run_error("planx:spacesyntax", {"NETWORK": net, "RADII": text_in, "OUTPUT": "memory:"})
        check(f"space syntax radii '{text_in}' gives a plain message",
              raised and "could not convert" not in text and "radi" in text.lower(), text[:200])
    fac = points("EPSG:32635", [(0, 0)])
    raised, text = run_error("planx:serviceareas", {
        "NETWORK": net, "FACILITIES": fac, "BREAKS": "ten minutes",
        "EDGES": "memory:", "AREAS": "memory:", "CIRCLES": "memory:", "SUMMARY": "memory:"})
    check("service area breaks 'ten minutes' gives a plain message",
          raised and "could not convert" not in text and "ten minutes" in text, text[:200])


def test_one_line_extent():
    """A single east-west street has a zero-height extent; it is not 'no extent'."""
    from qgis.core import QgsCoordinateTransformContext
    from planx.algorithms import _units
    gu = _units.GroundUnits(QgsVectorLayer("LineString?crs=EPSG:32635", "x", "memory").crs(),
                            QgsCoordinateTransformContext())
    try:
        s = gu.scale(QgsRectangle(500000, 4540000, 501000, 4540000))
        check("zero-height extent converts to ground metres", 0.99 < s < 1.01, f"scale={s:.5f}")
    except QgsProcessingException as exc:
        check("zero-height extent converts to ground metres", False, str(exc)[:120])
    fac = points("EPSG:32635", [(500000, 4540000)])
    one = lines("EPSG:32635", [[(0, 0), (1000, 0)]], attrs=[["x", 1, NULL]], origin=(500000, 4540000))
    try:
        r = run("planx:serviceareas", {"NETWORK": one, "FACILITIES": fac, "BREAKS": "300",
                                       "EDGES": "memory:", "AREAS": "memory:", "CIRCLES": "memory:",
                                       "SUMMARY": "memory:"})
        check("service areas on a one-line east-west network runs", r["EDGES"].featureCount() == 1)
    except Exception as exc:  # noqa: BLE001
        check("service areas on a one-line east-west network runs", False, str(exc)[:160])


# ------------------------------------------------------------------ styling
def _luminance(color):
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(color.red()) + 0.7152 * ch(color.green()) + 0.0722 * ch(color.blue())


def _contrast_on_white(color):
    return 1.05 / (_luminance(color) + 0.05)


def _graduated(layer):
    renderer = layer.renderer()
    if renderer is None or renderer.type() != "graduatedSymbol":
        return None, []
    ranges = sorted(renderer.ranges(), key=lambda r: r.lowerValue())
    return renderer.classAttribute(), [r.symbol().color() for r in ranges]


def _styled_layer(field, values, geometry="LineString"):
    from planx.algorithms.base import decorate_result_layer
    layer = QgsVectorLayer(f"{geometry}?crs=EPSG:32635&field={field}:double", "t", "memory")
    feats = []
    for i, v in enumerate(values):
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(i, 0), QgsPointXY(i + 1, 0)]))
        f.setAttributes([v])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    decorate_result_layer(layer, "planx:test", None)
    return layer


def _greenish(c):
    return c.green() > c.red()


def _reddish(c):
    return c.red() > c.green()


def test_legend_direction():
    values = [float(v) for v in range(20)]
    for field in ("walk_score", "score"):
        attr, colours = _graduated(_styled_layer(field, values))
        check(f"legend: high {field} is the good colour, low is the bad one",
              attr == field and colours and _greenish(colours[-1]) and _reddish(colours[0]),
              f"low={colours[0].name() if colours else None} high={colours[-1].name() if colours else None}")
    attr, colours = _graduated(_styled_layer("risk", values))
    check("legend: high risk is the bad colour",
          colours and _reddish(colours[-1]) and _greenish(colours[0]),
          f"low={colours[0].name() if colours else None} high={colours[-1].name() if colours else None}")
    worst = min((_contrast_on_white(c[0]) for c in (
        _graduated(_styled_layer(f, values))[1] for f in ("walk_score", "risk", "centrality"))
        if c), default=0.0)
    check("legend: the lowest class is visible on a white map (contrast >= 3:1)", worst >= 3.0,
          f"lowest-class contrast {worst:.2f}:1")


def test_space_syntax_and_service_area_styling():
    from planx.algorithms.base import PlanXAlgorithm
    grid = lines("EPSG:32635", GRID)
    out = run("planx:spacesyntax", {"NETWORK": grid, "RADII": "15, n", "OUTPUT": "memory:"})["OUTPUT"]
    attr, colours = _graduated(out)
    check("space syntax output is styled on NAIN_n or NACH_n", attr in ("NAIN_n", "NACH_n"),
          f"renderer={out.renderer().type() if out.renderer() else None} field={attr}")
    idx = out.fields().lookupField("NAIN_n")
    alias = out.attributeAlias(idx) if idx >= 0 else ""
    check("space syntax alias is readable", alias == "Normalised angular integration (radius n)",
          f"NAIN_n alias={alias!r}; NACH_15 alias="
          f"{out.attributeAlias(out.fields().lookupField('NACH_15'))!r}")

    fac = points("EPSG:32635", [(0, 0)])
    res = run("planx:serviceareas", {"NETWORK": grid, "FACILITIES": fac, "BREAKS": "10, 20, 30",
                                     "EDGES": "memory:", "AREAS": "memory:", "CIRCLES": "memory:",
                                     "SUMMARY": "memory:"})
    edges = res["EDGES"]
    renderer = edges.renderer()
    rtype = renderer.type() if renderer else None
    cats = [c.value() for c in renderer.categories()] if rtype == "categorizedSymbol" else []
    check("service area streets are styled by band as categories",
          rtype == "categorizedSymbol" and renderer.classAttribute() == "band"
          and sorted(float(c) for c in cats) == [10.0, 20.0, 30.0],
          f"renderer={rtype} categories={cats}")
    _ = PlanXAlgorithm


def test_aliases_and_amenity_names():
    grid = lines("EPSG:32635", GRID)
    origins = points("EPSG:32635", [(5, 0), (25, 30)])
    amen = points("EPSG:32635", [(30, 0)], name="primary_schools_and_colleges")
    out = run("planx:accessscore", {"ORIGINS": origins, "NETWORK": grid, "AMENITIES": [amen],
                                    "OUTPUT": "memory:"})["OUTPUT"]
    names = [f.name() for f in out.fields()]
    check("amenity column named from the whole layer name", "t_primary_schools_and_colleges" in names,
          f"fields={names}")
    idx = out.fields().lookupField("t_primary_schools_and_colleges")
    alias = out.attributeAlias(idx) if idx >= 0 else ""
    check("amenity column alias reads as minutes to the layer",
          "primary_schools_and_colleges" in alias and "minutes" in alias.lower(), f"alias={alias!r}")


# --------------------------------------------------------------------- tags
def _search(registry_algs, query):
    """Word-prefix search over display name and tags, as a planner types it."""
    import re
    q = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]
    hits = []
    for alg in registry_algs:
        words = set(re.split(r"[^a-z0-9]+", " ".join([alg.displayName()] + list(alg.tags())).lower()))
        if all(any(w.startswith(t) for w in words) for t in q):
            hits.append(alg.name())
    return hits


def test_tags():
    algs = QgsApplication.processingRegistry().providerById("planx").algorithms()
    empty = [a.name() for a in algs if not list(a.tags())]
    check("every tool has search tags", not empty and len(algs) >= 80, f"{len(algs)} tools; empty={empty[:6]}")
    expect = {
        "integration": "spacesyntax", "betweenness": "networkcentrality", "choice": "spacesyntax",
        "earthquake": "groundmotion", "15 minute": "accessscore", "bike": "cyclingstress",
        "bus": "ptal", "gtfs": "gtfsimport", "isochrone": "serviceareas", "depthmap": "spacesyntax",
        "isovist": "isovistfield", "land use": "landusebalance", "walkability": "walkability",
        "morphology": "buildingmetrics", "viewshed": "viewshed", "seismic": "liquefaction",
    }
    for query, alg_name in expect.items():
        hits = _search(algs, query)
        check(f"search '{query}' finds {alg_name}", alg_name in hits, f"hits={hits[:8]}")
    check("search 'bus' does not hit network robustness",
          "networkrobustness" not in _search(algs, "bus"), f"hits={_search(algs, 'bus')}")


# -------------------------------------------------------------- raster edge
def test_no_gdal_window_errors(tmp):
    from osgeo import gdal
    import numpy as np
    messages = []

    def handler(cls, code, msg):
        messages.append(f"{code}: {msg}")

    path = os.path.join(tmp, "dem_edge.tif")
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(path, 20, 20, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((500000.0, 5.0, 0.0, 4540100.0, 0.0, -5.0))
    from osgeo import osr
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32635)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(np.add.outer(np.arange(20.0), np.arange(20.0)).astype("float32"))
    ds.GetRasterBand(1).SetNoDataValue(-9999)
    ds = None
    dem = QgsRasterLayer(path, "dem")
    # streets that end exactly on the raster's east and south edges, and one past it
    net = lines("EPSG:32635", [[(0, 50), (100, 50)], [(50, 100), (50, 0)], [(80, 20), (130, 20)]],
                attrs=[["e", 1, 1.0], ["s", 1, 1.0], ["o", 1, 1.0]], origin=(500000.0, 4540000.0))
    gdal.PushErrorHandler(handler)
    try:
        run("planx:walkingslope", {"NETWORK": net, "DEM": dem, "SAMPLE_STEP": 10.0, "OUTPUT": "memory:"})
        run("planx:walkability", {"NETWORK": net, "DEM": dem, "RADIUS": 50.0, "OUT_SEGMENTS": "memory:"})
    finally:
        gdal.PopErrorHandler()
    window = [m for m in messages if "access window" in m.lower()]
    check("raster sampling on the raster edge raises no GDAL access-window errors",
          not window, f"{len(window)} errors, e.g. {window[:1]}")


def polygons(crs, rects, fields, attrs, name="polys"):
    layer = QgsVectorLayer(f"Polygon?crs={crs}&field={fields}", name, "memory")
    feats = []
    for rect, values in zip(rects, attrs):
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(*rect)))
        f.setAttributes(values)
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    layer.updateExtents()
    return layer


def _near(value, target, share=0.005):
    return not _is_null(value) and abs(float(value) - target) <= share * abs(target)


def _one_way_block():
    """A -> B is 100 m and one-way; from B back to A it is 300 m round the block.

    The person lives at A and the facility is at B, so the trip is 100 m; a
    search outward from the facility reads the 300 m of the way back.
    """
    crs, ox, oy = "EPSG:32635", 500000.0, 4500000.0
    net = lines(crs, [[(0, 0), (100, 0)], [(100, 0), (100, 100)], [(100, 100), (0, 100)], [(0, 100), (0, 0)]],
                fields="name:string&field=dir_code:integer",
                attrs=[["ab", 1], ["b", 0], ["c", 0], ["d", 0]], origin=(ox, oy))
    home = points(crs, [(ox, oy)], attrs=[["home", 10.0]])
    school = points(crs, [(ox + 100, oy)], fields="fid_:string&field=cap:double",
                    attrs=[["school", 20.0]], name="school")
    return net, home, school, ox, oy


def test_costs_run_to_the_facility():
    net, home, school, ox, _oy = _one_way_block()
    res = run("planx:nearestfacility", {
        "NETWORK": net, "DEMAND": home, "FACILITIES": school, "FACILITY_ID": "fid_",
        "OUTPUT": "memory:", "ROUTES": "memory:", "SUMMARY": "memory:"})
    cost = next(res["OUTPUT"].getFeatures())["net_cost"]
    check("nearest facility: the cost is that of the trip to the facility (100 m)", _near(cost, 100), f"{cost}")
    route = next(res["ROUTES"].getFeatures())
    first = route.geometry().asPolyline()[0]
    check("nearest facility: the route runs from the demand along the one-way street",
          _near(route["length_m"], 100) and abs(first.x() - ox) < 1e-6, f"{route['length_m']}, starts x={first.x() - ox:g}")

    res = run("planx:accessscore", {"ORIGINS": home, "NETWORK": net, "AMENITIES": [school], "SPEED": 6.0,
                                    "THRESHOLD": 2.0, "THRESHOLDS": "2", "OUTPUT": "memory:"})
    row = next(res["OUTPUT"].getFeatures())
    check("access score: 1 minute to the amenity, inside the 2-minute threshold",
          _near(row["t_school"], 1.0) and row["score"] == 100.0, f"t={row['t_school']} score={row['score']}")

    res = run("planx:facilityadequacy", {
        "NETWORK": net, "DEMAND": home, "POP_FIELD": "pop", "FACILITIES": school, "FACILITY_ID": "fid_",
        "CAPACITY_FIELD": "cap", "MAX_COST": 200.0, "FCA_DECAY": 0.0, "OUT_FACILITIES": "memory:", "OUT_DEMAND": "memory:"})
    row = next(res["OUT_DEMAND"].getFeatures())
    check("facility adequacy: home is covered, 100 m from the school, 20 places for 10 people",
          row["covered"] == 1 and _near(row["net_cost"], 100) and _near(row["fca_access"], 2.0),
          f"covered={row['covered']} cost={row['net_cost']} fca={row['fca_access']}")


def test_siting_costs_run_to_the_facility():
    """The 200 m catchment holds the 100 m trip, not the 300 m way back."""
    net, home, school, ox, oy = _one_way_block()
    res = run("planx:capacitatedallocation", {
        "NETWORK": net, "DEMAND": home, "POP_FIELD": "pop", "FACILITIES": school, "FACILITY_ID": "fid_",
        "CAPACITY_FIELD": "cap", "MAX_COST": 200.0, "OUT_DEMAND": "memory:", "OUT_FACILITIES": "memory:"})
    row = next(res["OUT_DEMAND"].getFeatures())
    check("capacitated allocation: home is assigned to the school, 100 m away",
          row["status"] == "Assigned" and _near(row["net_cost"], 100), f"{row['status']} {row['net_cost']}")

    res = run("planx:capacitatedsiting", {
        "NETWORK": net, "DEMAND": home, "POP_FIELD": "pop", "CANDIDATES": school, "CANDIDATE_ID": "fid_",
        "CAPACITY_FIELD": "cap", "P": 1, "MAX_COST": 200.0,
        "OUT_SITES": "memory:", "OUT_ALLOCATION": "memory:", "OUT_UNCOVERED": "memory:"})
    costs = [f["net_cost"] for f in res["OUT_ALLOCATION"].getFeatures()]
    check("capacitated siting: home is served by the site, 100 m away",
          len(costs) == 1 and _near(costs[0], 100) and res["OUT_UNCOVERED"].featureCount() == 0,
          f"costs={costs} uncovered={res['OUT_UNCOVERED'].featureCount()}")

    res = run("planx:facilitylocation", {
        "NETWORK": net, "DEMAND": home, "POP_FIELD": "pop", "CANDIDATES": school, "CANDIDATE_ID": "fid_",
        "METHOD": 0, "P": 1, "RADIUS": 200.0, "OUT_SITES": "memory:", "OUT_ASSIGN": "memory:"})
    row = next(res["OUT_ASSIGN"].getFeatures())
    check("facility location: home is covered by the site, 100 m away",
          row["covered"] == 1 and _near(row["net_cost"], 100), f"covered={row['covered']} cost={row['net_cost']}")

    park = polygons("EPSG:32635", [(ox + 90, oy - 10, ox + 110, oy + 10)], "gid:string", [["park"]])
    res = run("planx:greenaccess", {"NETWORK": net, "DEMAND": home, "POP_FIELD": "pop", "GREENS": park,
                                    "HIERARCHY": "0.01=200", "OUT_DEMAND": "memory:", "OUT_SUMMARY": "memory:"})
    row = next(res["OUT_DEMAND"].getFeatures())
    check("green access: the park is 100 m away, inside its 200 m",
          row["ok_c1"] == 1 and _near(row["d_c1"], 100), f"ok={row['ok_c1']} d={row['d_c1']}")


def test_ptal_walks_to_the_stop(tmp):
    """At 6 km/h the stop is 1 minute away and the way back takes 3."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform
    net, home, _school, ox, oy = _one_way_block()
    xf = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:32635"),
                                QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
    stop = xf.transform(QgsPointXY(ox + 100, oy))
    feed = os.path.join(tmp, "one_stop.zip")
    _write_gtfs(feed, [(stop.x(), stop.y()), (stop.x() + 0.1, stop.y())])  # the second stop is out of reach
    res = run("planx:ptal", {"FILE": feed, "DAY": "20260302", "WINDOW_START": 8.0, "WINDOW_END": 9.0,
                             "NETWORK": net, "ORIGINS": home, "WALK_SPEED": 6.0, "BUS_CATCHMENT": 2.0,
                             "RAIL_CATCHMENT": 2.0, "BUS_RELIABILITY": 2.0, "OUTPUT": "memory:"})
    row = next(res["OUTPUT"].getFeatures())
    # Two departures an hour: wait 15 + 2 minutes, walk 1, so EDF = 30 / 18.
    check("PTAL: the walk goes to the stop, 1 minute, inside the 2-minute catchment",
          row["n_saps"] == 1 and _near(row["ptal_ai"], 30 / 18), f"saps={row['n_saps']} ai={row['ptal_ai']}")


def test_help_names_the_direction():
    from qgis.core import QgsApplication as App
    help_of = lambda name: App.processingRegistry().algorithmById(f"planx:{name}").shortHelpString()
    check("service areas: the help says which way the search runs",
          "outward from the facility" in help_of("serviceareas"))
    check("PTAL: the help says that one-way rules apply to the walk",
          "prepare a walking network as two-way" in help_of("ptal"))


def test_one_way_crossroads():
    crs, ox, oy = "EPSG:32635", 500000.0, 4500000.0
    net = lines(crs, [[(-50, 0), (0, 0)], [(0, 50), (0, 0)], [(0, -50), (0, 0)], [(0, 0), (50, 0)]],
                fields="name:string&field=dir_code:integer",
                attrs=[[str(i), 1] for i in range(4)], origin=(ox, oy))
    res = run("planx:streetmorphology", {"NETWORK": net, "NODES": "memory:", "SUMMARY": "memory:"})
    centre = [f for f in res["NODES"].getFeatures()
              if f.geometry().asPoint().distance(QgsPointXY(ox, oy)) < 1e-6][0]
    check("street morphology: a crossroads of one-way streets is an intersection of degree 4",
          centre["degree"] == 4 and centre["node_type"] == "intersection", f"{centre['degree']} {centre['node_type']}")


def test_gravity_counts_opportunities():
    crs, ox, oy = "EPSG:32635", 500000.0, 4500000.0
    net = lines(crs, [[(0, 0), (100, 0)]], origin=(ox, oy))
    home = points(crs, [(ox, oy)], attrs=[["home", 10.0]])
    shops = points(crs, [(ox + 100, oy), (ox + 100, oy)], name="shops")
    res = run("planx:gravityaccess", {"ORIGINS": home, "OPPORTUNITIES": shops, "NETWORK": net, "OUTPUT": "memory:"})
    row = next(res["OUTPUT"].getFeatures())
    check("gravity access: two shops at one junction are two opportunities",
          row["n_opps"] == 2 and row["acc_cum"] == 2.0, f"n_opps={row['n_opps']} acc_cum={row['acc_cum']}")


def test_zero_storeys_and_heights():
    """0 storeys / 0 m is an unknown value, as NULL is: the default applies."""
    crs, x, y = "EPSG:32635", 500000.0, 4500000.0
    # Three 20 x 20 m buildings on a 100 x 100 m block.
    rects = [(x + a, y + 10, x + a + 20, y + 30) for a in (10, 40, 70)]
    blds = polygons(crs, rects, "storeys:double&field=height:double", [[0.0, 0.0], [NULL, NULL], [2.0, 5.0]])
    block = polygons(crs, [(x, y, x + 100, y + 100)], "bid:string", [["b"]])
    feedback = Feedback()
    res = run("planx:spacematrix", {"BUILDINGS": blds, "LEVELS_FIELD": "storeys", "DEFAULT_LEVELS": 3.0,
                                    "BLOCKS": block, "OUTPUT": "memory:"}, feedback)
    row = next(res["OUTPUT"].getFeatures())
    check("spacematrix: 0 storeys takes the default (400 x (3 + 3 + 2) = 3200 m2, FSI 0.32)",
          _near(row["gfa_m2"], 3200) and _near(row["fsi"], 0.32), f"gfa={row['gfa_m2']:.1f} fsi={row['fsi']:.4f}")
    check("spacematrix: the log counts the buildings on the default",
          any("2 of 3 buildings" in m for m in feedback.infos))
    feedback = Feedback()
    res = run("planx:frontalarea", {"BUILDINGS": blds, "HEIGHT_FIELD": "height", "DEFAULT_HEIGHT": 10.0,
                                    "WIND_DIR": 0.0, "CELL_SIZE": 100.0, "OUTPUT": "memory:"}, feedback)
    row = next(res["OUTPUT"].getFeatures())
    check("frontal area: 0 m takes the default (20 x (10 + 10 + 5) / 10000 = 0.05)",
          _near(row["lambda_f"], 0.05), f"lambda_f={row['lambda_f']:.4f}")
    check("frontal area: the log counts the buildings on the default",
          any("2 of 3 buildings" in m for m in feedback.infos))


def test_p90_p10_without_a_value():
    pts = points("EPSG:32635", [(500000.0 + i, 4500000.0) for i in range(4)],
                 attrs=[[str(i), float(i)] for i in range(4)])
    feedback = Feedback()
    res = run("planx:accessequity", {"INPUT": pts, "VALUE_FIELD": "pop",
                                     "OUT_POINTS": "memory:", "OUT_SUMMARY": "memory:"}, feedback)
    ratio = next(res["OUT_SUMMARY"].getFeatures())["p90_p10"]
    check("access equity: P90/P10 is NULL, not 0, when P10 is 0", _is_null(ratio), f"{ratio}")
    check("access equity: the log says why", any("undefined (P10 is 0 or below)" in m for m in feedback.infos))
    pts = points("EPSG:32635", [(500000.0 + i, 4500000.0) for i in range(4)],
                 attrs=[[str(i), float(i - 2)] for i in range(4)])
    feedback = Feedback()
    res = run("planx:accessequity", {"INPUT": pts, "VALUE_FIELD": "pop",
                                     "OUT_POINTS": "memory:", "OUT_SUMMARY": "memory:"}, feedback)
    ratio = next(res["OUT_SUMMARY"].getFeatures())["p90_p10"]
    check("access equity: a negative P10 gives the same reason",
          _is_null(ratio) and any("P10 is 0 or below" in m for m in feedback.infos), f"{ratio}")


def main():
    application = QgsApplication([], False)
    application.initQgis()
    from processing.core.Processing import Processing
    Processing.initialize()
    from planx.provider import PlanXProvider
    provider = PlanXProvider()
    QgsApplication.processingRegistry().addProvider(provider)
    tmp = tempfile.mkdtemp(prefix="planx_outputs_")
    tests = [
        test_attributes_preserved, test_trip_chain, test_gravity_warns, test_null_cost,
        lambda: test_cancel_raises(tmp), test_feet_crs, test_friendly_errors, test_one_line_extent,
        test_legend_direction, test_space_syntax_and_service_area_styling,
        test_aliases_and_amenity_names, test_tags, lambda: test_no_gdal_window_errors(tmp),
        lambda: test_gtfs_overnight_and_unplaced_stops(tmp), lambda: test_unrelated_layer_untouched(tmp),
        test_costs_run_to_the_facility, test_siting_costs_run_to_the_facility,
        lambda: test_ptal_walks_to_the_stop(tmp), test_help_names_the_direction,
        test_one_way_crossroads, test_gravity_counts_opportunities,
        test_zero_storeys_and_heights, test_p90_p10_without_a_value,
    ]
    for test in tests:
        try:
            test()
        except Exception:  # noqa: BLE001 - a crash is a failure of that test, not of the suite
            check(getattr(test, "__name__", "test"), False, traceback.format_exc().splitlines()[-1])
            traceback.print_exc()
    failed = [name for name, ok in RESULTS if not ok]
    print(f"PLANX_OUTPUTS: {'PASS' if not failed else 'FAIL'} "
          f"({len(RESULTS) - len(failed)}/{len(RESULTS)})", flush=True)
    sys.stdout.flush()
    os._exit(0 if not failed else 1)


if __name__ == "__main__":
    main()

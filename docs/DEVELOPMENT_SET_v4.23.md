# PlanX 4.23.0 — development set

Written 2026-11-04 by the master engineer from two independent audits of
4.22.2 (PX-CODE: numbers and robustness against hand/brute-force values;
PX-UX: first use, legibility, truth, demand), offscreen on QGIS 3.44 and 4.2,
zero network traffic. Evidence: `px/px-code`, `px/px-ux` in the session
scratchpad.

Most engines check out (betweenness, closeness, 2SFCA, GTFS calendar, SVF,
Hazus tables, PTAL bands), and the Hub scan is clean. What hurts: one
space-syntax measure is wrong, the demand chain is broken, failures and
cancels read as results, and planners cannot find or read the tools. Demand:
the Space Syntax Toolkit (60k downloads) and QNEAT3 (240k) are not QGIS 4
ready — PlanX can be their QGIS 4 home if it is right and findable.

## 1. Problems
| # | Harm | Where |
|---|------|-------|
| P1 | Angular choice counts back-tracking routes (undirected dual graph): a dead-end segment gets CH 1 instead of 0; choice/NACH wrong at every T/X junction with a straight continuation. | `engine/graphs.py:345-381` |
| P2 | Trip Generation writes a NoGeometry table that Gravity Distribution refuses, although the help chains them; NULL pop → 0 trips, NaN written as NaN. | `alg_trip_generation.py:103` |
| P3 | Gravity: an island zone loses its trips (100 of 200) with only an info line; power deterrence with zero intrazonal cost → intrazonal share 1.0. | `engine/demand.py:16-72`, `alg_gravity_model.py:200` |
| P4 | GTFS stop_times with empty (non-timepoint) times skipped: departures undercounted (Stop Frequencies, PTAL). | `engine/transit.py:140` |
| P5 | NULL/zero network cost silently becomes the edge length in layer units. | `algorithms/base.py:371-373`, `graphs.py:109` |
| P6 | Cancel returns a half-computed layer (space syntax, PTAL, gravity); no-SciPy path leaves uninitialised rows. | `alg_space_syntax.py:124-150`, `engine/paths.py:54-58` |
| P7 | Radii and breaks in map units with no conversion or warning (feet CRS: 400 = 400 ft while len_m says 121.9). | space syntax, service areas |
| P8 | A one-line east-west network fails "no extent"; global space syntax ~n² in pure Python (20k ≈ 30 min) with a warning only above 20k. | `_units.py:129` |
| P9 | Raw Python errors reach users (e.g. breaks "ten minutes", radii "400m"). | `alg_service_areas.py:35`, `engine/syntax.py:36` |
| P10 | Default legend paints high values red for every field (best walkability looks like a hazard); lowest class nearly invisible; space syntax and service-area outputs unstyled. | `algorithms/base.py:231-246` |
| P11 | Findability: all 84 tools have empty `tags()`; the dock matches display names only ("betweenness", "integration", "earthquake", "15 minute", "bike" find nothing; "bus" hits "Robustness"). | `studio_dock.py:247` |
| P12 | Dashboard dock never reachable though the Hub text promises it; it leaks project-signal lambdas. | `dashboard_dock.py`, `planx.py` |
| P13 | Night Mapping tool list 1.36:1; dashboard and buttons below 4.5:1 everywhere; settings in the registry (`QSettings("PlanX",…)`) instead of the profile; dock min widths 416-505 px; aliases like "Nain N", amenity columns cut to 8 characters; tooltips = 2,000-character help; rate URL pinned to v=4.11.0; ~710 GDAL "access window out of range" errors per matrix run from sampling outside rasters. | |
| P14 | Truth: group counts sum to 85 (Network Analysis 9 vs 8); README badge QGIS 3.22+ vs 3.28; tracker 404; badges/CITATION GitHub vs metadata GitLab. | metadata, README |
| P15 | Tests: an attribute-wiping mutation and an unweighted 2SFCA step survive the engine tests; the catalog suite depends on the monorepo layout. | |

## 2. Delivers
1. Correct space syntax (directed segment ends, as depthmapX), demand chain
   that works end to end, gravity that warns, complete GTFS departures (P1-P4).
2. No silent failures: cost NULLs counted and refused or warned, cancel
   raises, units converted or warned, friendly input errors, edge cases (P5-P9).
3. Readable maps: per-field direction (higher is better or worse), visible
   low class, styled flagship outputs (P10).
4. Findable and legible: tags for every tool, a smarter dock search, the
   dashboard reachable, contrast ≥ 4.5:1, profile settings, plain aliases
   (P11-P13).
5. Honest listing and docs; honest tests (P14, P15).

## 3. Implementers
| Agent | Owns |
|-------|------|
| PX-ENG | `engine/**`, `tests/test_engine.py` |
| PX-ALG | `algorithms/**` (incl. `base.py`, `_units.py`), `provider.py`, `tests/qgis_runtime_algorithm_matrix.py`, new `tests/test_outputs_qgis.py` |
| PX-UI | `planx.py`, `studio_dock.py`, `dashboard_dock.py`, `collect.py`, `tests/smoke_plugin.py`, new `tests/test_docks_qgis.py` |
| PX-DOCS | `README.md`, `CHANGELOG.md`, `CITATION.cff`, `metadata.txt`, `docs/**` except this file, `tests/smoke_provider_catalog.py` (layout independence only) |

## 4. Rules
Offscreen; every QGIS run with a fresh `QGIS_CUSTOM_CONFIG_PATH`; zero
public network; QGIS 3.28 / Python 3.9, both runtimes; Hub scan rules; red
before green; no git writes; no pf verify.

## 5. Status
- 2026-11-04: audits done; set written; implementers launched.

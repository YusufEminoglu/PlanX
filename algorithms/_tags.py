# -*- coding: utf-8 -*-
"""Search tags for every PlanX tool.

A planner looks for "betweenness", "integration", "earthquake", "15 minute
city" or "bike lanes" - words from the field, not from our display names. QGIS
searches ``tags()`` in the Processing toolbox and the Studio dock searches them
too, so each tool lists the words a planner would type to find it: the method's
own name, its synonyms in the literature, and the names of the tools it
replaces (depthmapX, the Space Syntax Toolkit, QNEAT3). Group words are added
by :func:`tags_for`, so they are not repeated here.
"""
from __future__ import annotations

_NETWORK = ("network", "street network", "routing", "shortest path", "dijkstra", "qneat3")
_SYNTAX = ("space syntax", "depthmap", "depthmapx", "space syntax toolkit", "segment analysis",
           "angular analysis", "integration", "choice", "nain", "nach", "betweenness",
           "closeness", "centrality", "axial", "movement potential", "to-movement",
           "through-movement", "hillier")
_ACCESS = ("accessibility", "access", "catchment", "proximity", "walking distance")
_SOLAR = ("solar", "sun", "daylight", "insolation", "microclimate")
_SEISMIC = ("earthquake", "seismic", "hazard", "disaster", "risk", "resilience")
_TRANSIT = ("transit", "public transport", "bus", "tram", "metro", "rail", "gtfs")
_DEMAND = ("travel demand", "four-step model", "transport model", "trips", "traffic")
_CYCLE = ("bike", "bicycle", "cycling", "cycle lanes", "bike lanes", "lts",
          "level of traffic stress")
_MORPH = ("morphology", "urban form", "urban morphology", "momepy", "built form")
_POP = ("population", "demography", "housing", "census")
_SCENARIO = ("scenario", "comparison", "planning alternatives", "what if")
_GREEN = ("green", "park", "open space", "green infrastructure", "ecology")
_VIEW = ("visibility", "view", "sight", "visual")

TAGS = {
    # Network analysis
    "preparenetwork": _NETWORK + ("topology", "clean network", "snap", "one-way", "cost"),
    "odmatrix": _NETWORK + ("od matrix", "origin destination", "cost matrix", "distance matrix"),
    "odroutes": _NETWORK + ("routes", "origin destination", "od routes", "paths"),
    "serviceareas": _NETWORK + _ACCESS + ("isochrone", "service area", "pedshed", "drive time",
                                          "walk time", "buffer"),
    "nearestfacility": _NETWORK + _ACCESS + ("closest facility", "nearest", "allocation"),
    "linkcriticality": _NETWORK + ("criticality", "vulnerability", "link removal", "resilience",
                                   "bridges"),
    "deadends": _NETWORK + ("dead end", "cul-de-sac", "culs-de-sac", "connectivity", "permeability"),
    "networkrobustness": _NETWORK + ("resilience", "vulnerability", "attack", "failure",
                                     "connectivity", "redundancy"),
    # Centrality and space syntax
    "networkcentrality": _NETWORK + ("centrality", "betweenness", "closeness", "straightness",
                                     "multiple centrality assessment", "mca", "node centrality",
                                     "space syntax"),
    "spacesyntax": _SYNTAX,
    # Morphology
    "buildingmetrics": _MORPH + ("building", "footprint", "compactness", "elongation", "height",
                                 "floor area"),
    "tessellation": _MORPH + ("tessellation", "voronoi", "morphological cell", "plots"),
    "spacematrix": _MORPH + ("spacematrix", "density", "fsi", "gsi", "far", "coverage",
                             "building density"),
    "streetmorphology": _MORPH + ("street", "orientation", "intersection density",
                                  "block size", "grid", "street network morphology"),
    # Accessibility
    "accessscore": _ACCESS + ("15-minute city", "15 minute city", "fifteen minute city",
                              "x-minute city", "amenities", "walkability", "complete neighbourhood"),
    "gravityaccess": _ACCESS + ("gravity", "hansen", "2sfca", "two-step floating catchment",
                                "potential accessibility"),
    # Microclimate
    "shadowcasting": _SOLAR + ("shadow", "shade", "building shadow"),
    "skyviewfactor": _SOLAR + ("sky view factor", "svf", "urban canyon", "heat island"),
    "frontalarea": ("microclimate", "wind", "ventilation", "frontal area index", "roughness",
                    "urban heat island"),
    "sunhours": _SOLAR + ("sun hours", "sunlight hours", "right to light"),
    "solarirradiation": _SOLAR + ("irradiation", "radiation", "pv", "photovoltaic", "energy"),
    "annualsolar": _SOLAR + ("annual", "irradiation", "pv", "photovoltaic", "rooftop solar"),
    "heatriskgrid": ("heat", "heatwave", "urban heat island", "uhi", "climate", "vulnerability",
                     "risk", "microclimate"),
    # Plan standards
    "landusebalance": ("land use", "land-use", "zoning", "standards", "per capita", "mix",
                       "balance"),
    "facilityadequacy": _ACCESS + ("facility", "standards", "adequacy", "provision", "schools",
                                   "health", "social infrastructure"),
    "densitygrid": ("density", "population density", "grid", "hexagon", "heatmap", "kde"),
    "planaudit": ("plan audit", "standards", "compliance", "qa", "quality check", "zoning",
                  "land use"),
    # Reporting
    "performancereport": ("report", "dashboard", "indicators", "kpi", "performance", "summary"),
    "scenariocompare": _SCENARIO + ("compare", "difference", "before after"),
    "scenariorank": _SCENARIO + ("rank", "mcda", "multi-criteria", "topsis"),
    "scenariosnapshot": _SCENARIO + ("snapshot", "indicators", "kpi"),
    "scenariopipeline": _SCENARIO + ("pipeline", "batch", "workflow", "automation"),
    "democity": ("demo", "sample data", "tutorial", "synthetic city", "test data"),
    # Optimisation
    "facilitylocation": ("location allocation", "facility location", "p-median", "coverage",
                         "mclp", "siting", "optimisation", "optimization"),
    "capacitatedallocation": ("allocation", "capacity", "capacitated", "assignment",
                              "catchment", "school places", "optimisation"),
    "landallocation": ("land use", "land allocation", "zoning", "optimisation",
                       "linear programming", "suitability"),
    "paretoallocation": ("pareto", "multi-objective", "trade-off", "land use", "optimisation",
                         "nsga"),
    "capacitatedsiting": ("siting", "facility location", "capacity", "optimisation",
                          "new facilities"),
    # Equity
    "accessequity": ("equity", "justice", "fairness", "gini", "inequality", "accessibility"),
    "inequalitycurves": ("equity", "lorenz", "gini", "inequality", "concentration curve"),
    "equitycrosstab": ("equity", "crosstab", "cross tabulation", "deprivation", "income",
                       "inequality"),
    # Walkability
    "walkability": ("walkability", "walk score", "pedestrian", "walking", "walkable",
                    "intersection density", "land use mix"),
    "walkingslope": ("slope", "gradient", "walking", "pedestrian", "hills", "accessibility",
                     "wheelchair", "dem"),
    "streetcomfort": ("comfort", "pedestrian", "walking", "street quality", "shade", "trees"),
    "routequality": ("route quality", "pedestrian", "walking", "cycling", "route"),
    # Transit
    "gtfsimport": _TRANSIT + ("gtfs import", "stops", "timetable", "feed"),
    "transitfrequency": _TRANSIT + ("frequency", "headway", "departures", "service level"),
    "transitaccess": _TRANSIT + _ACCESS + ("stop access", "walk to stop"),
    "ptal": _TRANSIT + _ACCESS + ("ptal", "public transport accessibility level", "tfl",
                                  "london"),
    # Visibility
    "viewshed": _VIEW + ("viewshed", "line of sight", "dem", "intervisibility"),
    "isovistfield": _VIEW + _SYNTAX[:2] + ("isovist", "visibility graph", "vga", "field of view"),
    "visualexposure": _VIEW + ("visual exposure", "landmark", "visual impact", "skyline"),
    # Population and housing
    "populationprojection": _POP + ("projection", "forecast", "growth", "cohort"),
    "housingneeds": _POP + ("housing need", "dwellings", "households", "affordable housing"),
    "residentialcapacity": _POP + ("capacity", "dwellings", "density", "far", "buildable"),
    "popallocate": _POP + ("allocate", "disaggregate", "dasymetric", "buildings"),
    "arealinterpolation": _POP + ("areal interpolation", "dasymetric", "areal weighting",
                                  "boundary change"),
    # Environment and green
    "noisescreen": ("noise", "road noise", "traffic noise", "acoustic", "environment",
                    "health"),
    "greenaccess": _GREEN + _ACCESS + ("green space access", "who", "3-30-300"),
    "greenconnectivity": _GREEN + ("connectivity", "corridors", "habitat", "network"),
    "landscapemetrics": _GREEN + ("landscape metrics", "fragstats", "patch", "fragmentation",
                                  "land cover"),
    "leastcostcorridor": _GREEN + ("least cost path", "corridor", "resistance", "cost distance"),
    # Urban growth
    "landcoverchange": ("land cover", "change detection", "urbanisation", "growth", "sprawl"),
    "growthsim": ("urban growth", "simulation", "cellular automata", "sleuth", "sprawl",
                  "forecast"),
    "sprawlmetrics": ("sprawl", "urban growth", "compactness", "density", "fragmentation"),
    # Cycling
    "cyclingstress": _CYCLE,
    "lowstressislands": _CYCLE + ("low stress", "islands", "connectivity", "network gaps"),
    # Hazards
    "roademissions": ("emissions", "co2", "nox", "pm", "air quality", "traffic", "climate"),
    "airscreen": ("air quality", "pollution", "no2", "pm2.5", "emissions", "health",
                  "environment"),
    "flowaccumulation": ("flood", "hydrology", "flow accumulation", "drainage", "dem",
                         "runoff", "watershed"),
    "handindex": ("flood", "hand", "height above nearest drainage", "hydrology", "dem"),
    "floodexposure": ("flood", "exposure", "inundation", "risk", "buildings", "hazard"),
    # Travel demand
    "tripgeneration": _DEMAND + ("trip generation", "productions", "attractions"),
    "gravitymodel": _DEMAND + ("gravity model", "trip distribution", "od matrix", "furness"),
    "modesplit": _DEMAND + ("mode split", "mode choice", "logit", "modal share"),
    "trafficassignment": _DEMAND + ("traffic assignment", "user equilibrium", "frank-wolfe",
                                    "volume", "congestion"),
    "jobshousing": ("jobs housing balance", "employment", "commuting", "self-containment",
                    "land use"),
    "parkingdemand": ("parking", "parking demand", "car", "standards"),
    "parkingsupplybalance": ("parking", "parking supply", "car", "balance", "occupancy"),
    # Seismic
    "coseismiclandslide": _SEISMIC + ("landslide", "newmark", "slope stability", "co-seismic"),
    "groundmotion": _SEISMIC + ("ground motion", "pga", "shaking", "gmpe", "attenuation"),
    "liquefaction": _SEISMIC + ("liquefaction", "hazus", "soil"),
    "seismicdebris": _SEISMIC + ("debris", "rubble", "road blockage", "evacuation"),
    "seismicimpact": _SEISMIC + ("damage", "casualties", "hazus", "loss", "fragility",
                                 "vulnerability", "buildings"),
}


def tags_for(name, group=""):
    """Tags for tool ``name``: its own list plus the words of its group."""
    tags = list(TAGS.get(name, ()))
    if group:
        tags.append(group.lower())
    seen, unique = set(), []
    for tag in tags:
        key = tag.lower()
        if key not in seen:
            seen.add(key)
            unique.append(tag)
    return unique

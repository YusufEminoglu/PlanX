<div align="center">

<img src="icons/icon.png" width="96" alt="PlanX icon"/>

# PlanX

**Urban analytics for QGIS 3.28 to 4.x: segment space syntax, centrality, OD matrices, isochrones, accessibility, GTFS transit, morphology and many more planning tools, computed inside QGIS with no external plugins or services.**

[![QGIS](https://img.shields.io/badge/QGIS-3.28%20LTR%20%E2%86%92%204.x-589632?logo=qgis&logoColor=white)](https://plugins.qgis.org/plugins/planx/)
[![Version](https://img.shields.io/github/v/tag/YusufEminoglu/PlanX?label=version&color=blue)](https://github.com/YusufEminoglu/PlanX/tags)
[![License](https://img.shields.io/badge/license-GPL--3.0--or--later-orange)](LICENSE)
[![QGIS Plugin Hub](https://img.shields.io/badge/QGIS%20Hub-install-589632?logo=qgis&logoColor=white)](https://plugins.qgis.org/plugins/planx/)
[![Documentation](https://img.shields.io/badge/📖_Reference_Manual-84_algorithms-13a0a0)](https://geophilo.com/planx/manual.html)

<img src="docs/hero.png" width="800" alt="PlanX in action"/>

</div>

---

## Why PlanX?

### Advanced analysis platform

PlanX carries one analytical contract across its tools: prepared networks
support one-way routing and asymmetric costs in cost-aware tools; generated
layers receive readable field aliases, default styling, and reproducible
provenance fingerprints; and scenario snapshots retain that lineage. Accessibility includes cumulative
thresholds, distance decay, gravity and two-step floating catchments. Scenario
ranking adds Monte Carlo rank stability, while facility siting can certify
small heuristic solutions against the exact optimum. GTFS routing supports
walking transfers and departure-window P50/P90 reliability, Mode Split can
validate against observed shares, and Annual Solar can calibrate clear-sky
results with an EPW weather file. The Studio dock adds search by tool name,
group and keyword, favorites, recents, active-layer filtering, presets, and
guided workflows.

Urban analysts often combine several separate programs: depthmapX for space syntax, a routing plugin for isochrones, momepy for morphology, UMEP for shadows, a server for OD matrices. PlanX implements these methods inside QGIS: a NumPy analytics engine (SciPy speeds it up when present, with an identical pure-Python fallback) drives eighty-four Processing algorithms that run locally, run in batch mode and chain in the Model Designer.

### A QGIS 4 home for space syntax and offline isochrones

PlanX is one package for QGIS 3.28 LTR and QGIS 4.x, tested on both. On the
QGIS Plugin Hub's list for QGIS 4.0 (checked 2026-11-04) the Space Syntax
Toolkit does not appear, and neither does QNEAT3; its successor QNEAT 4.0
requires QGIS 4.0 or newer. If a space syntax or network workflow stopped at
the move to QGIS 4, this is what PlanX covers and what it does not:

| Task | In PlanX | Not in PlanX |
|------|----------|--------------|
| Segment angular analysis | Integration, choice, NACH and NAIN at metric radii and globally, on your own street centrelines. Choice is counted over directed segment ends, so a route never turns back out of the segment it entered. | Axial maps, all-line maps, convex spaces, axial step depth |
| Visibility | Isovist field (area, perimeter, radials, circularity, occlusivity on a point grid), DSM viewshed, landmark exposure | Visibility graph analysis (VGA) with visual integration |
| Isochrones | Service areas cut mid-street at the exact break, as street buffers, concave or convex hulls, with straight-line circles and the pedshed ratio | Interpolated travel-time rasters |
| Network costs | OD cost matrix with detour ratios, OD routes with path geometry, nearest facility, one-way streets and cost fields | Turn penalties at junctions |

Everything runs offline on the Python that ships with QGIS: no server, no
routing service and no pip install.

### Units

From 4.23.0 space syntax radii and service-area breaks (when routing by
length) are ground metres: PlanX converts them to the layer's units through
its CRS, so a layer in feet is measured correctly, and on EPSG:3857 away from
the equator the results differ from earlier versions. OD cost cutoffs and
every distance parameter whose label says map units are still read in the
layer's map units. A geographic CRS such as EPSG:4326 is refused; work in a
projected CRS in metres (a local UTM zone or your national grid).
Output columns whose names end in `_m`, `_m2`, `_km`, `_km2` or `_ha` are
ground measurements on the layer's ellipsoid. `planx:preparenetwork`'s
`length_m` and the network family's cost columns stay in the source CRS's
units, so a network prepared in metres keeps every cost in metres.

## 📖 Documentation

**[Reference manual](https://geophilo.com/planx/manual.html)** — 84 algorithms in 19 tool groups. Every algorithm is documented with theoretical background, mathematical formulation (378 numbered display equations), complete parameter tables, output field descriptions, QGIS symbolization guidance, interpretation guides, and academic references (451 entries, 344 with DOIs). The manual has search, a collapsible sidebar and a dark mode, and every tool's Help button in the Processing dialog and the PlanX Studio dock opens its own section.

**[Practical Guide — applied workflows & screenshots](https://geophilo.com/planx/guide/)** — the companion to the manual above: a **real 4-panel screenshot of every algorithm** (input data, parameters used, raw output, styled output), produced by running the PlanX engine headless in QGIS on **real open data for Utrecht, Netherlands** — OpenStreetMap, the Dutch BAG building register (32,812 buildings with build year), CBS neighbourhood and postcode statistics, the AHN national height model and the national GTFS feed. Each algorithm also gets a step-by-step workflow and interpretation notes.

## ✨ Features

- **Space syntax, embedded** — segment angular analysis (Hillier & Iida): integration, choice, **NACH/NAIN** at any metric radius, with choice counted over directed segment ends and NAIN normalised as Hillier, Yang & Turner (2012) publish it. Works on street centrelines; no depthmapX and no axial map needed.
- **The full centrality family** — degree, closeness (Wasserman–Faust + harmonic), straightness, **eigenvector** and exact **Brandes betweenness** on junctions *and* street segments, radius-limited or sampled for big networks.
- **Real network accessibility** — OD cost matrices with detour ratios, **exact service-area isochrones** (partial-edge trimming: reach ends mid-street, not at whole segments; street-buffer / concave-hull / convex-hull polygons, per-facility or merged) with straight-line **radius circles and the pedshed ratio** built in, nearest-facility allocation with load summaries and travel path geometries.
- **The four-step model, end to end** — **Traffic Assignment** loads the Gravity Distribution OD table onto the street network and solves Wardrop's **user equilibrium** with BPR volume-delay functions: **conjugate Frank-Wolfe** (default), Frank-Wolfe, MSA or all-or-nothing, one-way streets honoured, capacity from a field or lanes × per-lane capacity. Every street gets volume per direction, v/c, a screening LOS letter, congested time and vehicle-hours of delay, and a convergence table reports the **relative gap** of every iteration instead of assuming convergence. Gravity Distribution can now **calibrate beta** to an observed mean trip cost.
- **Accessibility as an instrument** — **Gravity Accessibility** counts opportunities, not just the nearest one: cumulative opportunities ("jobs within 30 minutes"), **Hansen** gravity potential and the **two-step floating catchment area** (E2SFCA) that shares each facility's capacity among everyone who can reach it — over a library of six decay functions (cumulative, linear, exponential, Gaussian, power, logistic), with the supply-conservation check printed after every run.
- **PTAL** — Transport for London's **Public Transport Accessibility Level** (bands 0–6b) from any GTFS feed and your own street network: walk catchments per mode, the AM-peak window, reliability allowances, every route counted once at its nearest stop, with the index split by bus, tram and rail.
- **Network robustness** — every **bridge** (a street whose loss alone splits the network), **percolation curves** under seeded random failure and a betweenness attack **recalculated after every batch**, the Schneider robustness index, and **global efficiency** with the share the most central links carry.
- **Data on the plan's own zones** — **Areal Interpolation** moves counts (split by area, totals preserved) and rates (area-weighted means, never split) from census tracts or any other source polygons to the plan's zones or a hexagon grid, optionally **dasymetric** over residential land or buildings, with the mass balance printed for every count; **Jobs-Housing Balance** gives every zone its local and **commute-shed** jobs-to-workers ratio on the street network, a 0–1 balance index, and the area-wide Duncan dissimilarity between jobs and workers.
- **Landscape ecology** — **Landscape Metrics** reports the FRAGSTATS families a landscape study quotes (class area and share, patches and patch density, largest patch, edge, shape, core area at an edge depth, the He et al. aggregation index, contagion, Shannon and Simpson diversity) in ground units on any projected raster; **Least-Cost Corridor** spreads accumulated cost across a resistance surface between two habitat sets and returns the cost surface, the least-cost path with its effective resistance, and the normalised corridor of near-optimal routes to protect.
- **Dead ends measured as streets, not points** — walks each cul-de-sac branch from the junction it leaves out to its turning head, so a dead-end street is one object you can measure, rank and map: branch length and depth in segments, the anchor junction, and a dead-end ratio by node count *and* by network length — the share of carriageway that only ever serves local traffic.
- **15-minute city scores** — walking time to the nearest amenity of every category plus a 0–100 composite, straight from your own layers.
- **Urban morphology** — momepy-style building form metrics, **morphological tessellation**, Spacematrix **GSI/FSI/OSR/L** with readable class labels, street orientation entropy & meshedness (Boeing).
- **Microclimate screening** — UMEP-style **shadow casting** for any date/time (embedded NOAA solar position), **Sun Hours** (whole-day direct-sun maps), clear-sky **Solar Irradiation** (shadow-aware beam + SVF-weighted diffuse, kWh/m²), **Annual Solar Potential** (year-long clear-sky irradiation from twelve representative-day sweeps, kWh/m²/yr, with an optional monthly raster), **Sky View Factor**, frontal-area wind-roughness grids, a vector **Heat Island Risk Grid**, **Road Emissions** (daily segment emissions) and **Air Quality Screening** (dispersion index grid with canyon effect and exposure bands).
- **Plan standards QA** — land-use balance against **configurable per-capita standards** (surplus/deficit per category), facility adequacy checking **capacity and distance together**, and dasymetric density grids.
- **Plan dashboard & report** — the **Plan Dashboard & Performance Report (HTML)** Processing tool builds a single-file report with score cards and inline SVG charts to share with stakeholders, and the **PlanX Dashboard** dock, opened from its button on the PlanX toolbar or from the Plugins > PlanX menu, shows live score cards and a Plan Performance Index history for the PlanX layers in the project.
- **Location-allocation optimization** — site new schools/clinics/parks among your candidates with the classic models: greedy **maximal coverage** (Church & ReVelle) and **p-median** with Teitz–Bart vertex substitution, on real network distances, existing facilities respected; plus **Capacitated Allocation** that sends demand to the nearest facility *with free capacity*, spilling to the next when full; and land-use allocation — assign parcels to uses to maximise suitability under per-use area targets, with optional **compactness/adjacency** objectives and a **Pareto-front** sweep that maps the suitability-versus-compactness trade-off and its knee — no external solver.
- **Multi-objective land-use allocation** — assign a land use to every parcel to **maximize suitability** while meeting a target area for each use (the spatial-allocation problem of plan-making): feed one suitability field per use (e.g. from Suitability Lab) and per-use area targets. Add a **compactness** weight so each use forms contiguous zones, and **adjacency rules** (`residential|industry=-2`) to keep incompatible uses apart, and get a styled land-use map plus a target-vs-allocated summary — greedy + capacity-respecting swap heuristic, no solver.
- **Accessibility equity** — measure how *fairly* access is shared, not just how much there is: population-weighted **Gini**, a **Theil index** split into between- and within-group inequality (the environmental-justice number), **P90/P10**, coefficient of variation and an **access-poverty share**, on any value (access score, travel time, distance); plus **Inequality Curves** — an exportable **Lorenz / concentration curve** and the **Atkinson index** at your chosen inequality aversion; and **Demographic Equity Cross-Tabs** — who actually holds the low values: representation ratios per subgroup × value class and the Duncan dissimilarity index.
- **Scenario A/B comparison & ranking** — snapshot plan alternatives with the batchable Scenario Snapshot tool, diff two snapshots metric by metric, or rank any number of snapshots into a composite score with direction-aware, weighted min-max normalisation.
- **No extra dependencies** — stock QGIS only: no other plugin, no GRASS modules, no servers, no pip installs. SciPy, shipped with the official Windows and macOS builds, speeds up shortest paths when present.
- **Transit from GTFS** — load and validate any GTFS feed (stops with departures, route service stats), map **stop frequencies and headways** for a time window, and compute **door-to-door walk+transit travel times** (RAPTOR-style earliest arrival with transfers, access/egress on the street network, always compared against walking).
- **Walkability studio** — a **Walkability Audit** scoring every street segment 0-100 from intersection density, land-use mix entropy, destinations, block length and slope (editable weights/breakpoints), and **Pedestrian Route Quality** routing over quality-weighted streets: the detour ratio, the mean walk score along the route, the share on low-scoring segments; plus **Walking Slope Comfort** profiling street segments against a DEM using Tobler speed, and **Street Environment Comfort** scoring segments from positive/negative point kernel densities.
- **Visibility** — DSM **viewsheds** (observer/target heights, radius), an **isovist field** (visible area, radials, circularity, occlusivity on a point grid — the VGA view) and **landmark visual exposure** (from where can it be seen — skyline and heritage screening).
- **Population & housing** — a **cohort-component projection** (Leslie matrix from a plain age-group rate table), a **housing needs assessment** (households, vacancy, losses, backlog), **residential capacity** (FAR arithmetic per parcel, district roll-up) and **population allocation** (apportioning a population increment over parcels using deterministic largest-remainder method) — projection feeds needs, capacity tests the zoning.
- **Environment screening** — a **road noise grid** (RLS-90-style emission, line-calibrated sampling, building screening, population exposure bands — screening, not compliance) and **green infrastructure**: park-hierarchy access on network distances and patch connectivity with per-patch dPC importance.
- **Cycling** — **Cycling Stress (LTS)** classifies street segments from speed, lanes, AADT and cycling infrastructure, then **Low-Stress Connectivity** maps the LTS-filtered cycling islands and destination-reach population.
- **Hazard screening** — **Flow Accumulation** (priority-flood fill, D8 flow, flow accumulation), **Height Above Nearest Drainage (HAND)**, **Inundation Mapping** and **Flood Exposure** (overlay with buildings and population to output exposed counts/shares and annotated receiver layers).
- **Travel demand** — **Trip Generation** (zone productions/attractions from population/employment rates), **Gravity Distribution** (doubly constrained Furness/IPF zone-to-zone flow balancing with exponential/power deterrence over network costs, optional beta calibration to an observed mean trip cost), **Mode Split** (multinomial logit shares and split flows for K modes) and **Traffic Assignment** (user equilibrium on the street network).
- **Urban growth** — **land-cover change** transition matrices, a deterministic **CA growth simulation** (year-of-conversion raster from a suitability surface, land demand and never-build constraints) and **sprawl metrics** around the SDG 11.3.1 LCRPGR ratio.
- **Batch Plan Auditor** — the whole battery in one run: access, walkability, balance, adequacy, green access and equity chained into a single scenario snapshot + report.
- **LUTI-lite scenario pipeline** — **Scenario Pipeline** chains cellular-automaton growth, allocates population growth to new development, and evaluates accessibility/walkability changes as a comparable scenario snapshot.
- **Interpretation built in** — every one of the eighty-four tools ends its help with a "How to read the results" section: what each output field means in planning terms, reference values where the literature has them, and what to do with the numbers next.
- **Checked numbers** — 877 engine unit checks against hand-computed values, QGIS tests for outputs (53 checks) and docks (8 checks), plus a runtime matrix that executes every one of the 84 algorithms on QGIS 3.44 LTR and on QGIS 4.2 (91 cases, 0 failures on either). Methods and sources: [docs/METHODS.md](docs/METHODS.md).
- **PlanX Studio toolbar panel** — click the PlanX toolbar icon to browse, search and launch the whole toolset. Every tool has its own icon and search keywords, so "betweenness", "earthquake" or "15 minute" find the right tool.

## 🚀 Installation

**From the QGIS Plugin Hub (recommended):** `Plugins → Manage and Install Plugins…` → search for **"PlanX"** → *Install*.

**From a release zip:** download the latest zip from [Releases](https://github.com/YusufEminoglu/PlanX/releases) → `Plugins → Install from ZIP`.

Requires QGIS 3.28 or newer, including QGIS 4.x. No external Python dependencies.

## 📖 Quick start

1. Run **Generate Demo City** with default parameters to instantly generate a complete set of synthetic urban layers (streets, buildings, land use, POIs, facilities, demand points, green polygons, and a DSM raster) in a projected metric CRS.
2. Run **Space Syntax (Segment Angular Analysis)** on the generated streets network with radii `800, n` and style by `NACH_800` — your first integration/choice map.
3. Run **Service Areas (Isochrones)** on the streets network using the generated facilities as input and breaks `250, 500, 1000` — trimmed catchment bands, straight-line circles and the **pedshed ratio** (network catchment ÷ circle) in one run.
4. Run **Building Form Metrics** or **Morphological Tessellation → Spacematrix Density** on the generated buildings for a density portrait.
5. Run **Multi-Amenity Access Score** on the demand points using the POIs and facilities for a 15-minute-city map.
6. Open PlanX from its toolbar icon, then run **Plan Dashboard & Performance Report (HTML)** from the Studio panel or Processing for a shareable one-file report.

## ⚙️ Reference

| Group | Tool | What it does |
|-------|------|--------------|
| Network Analysis | Prepare Network | Explode, node at intersections, dedupe, drop slivers, optional reprojection + spatial index |
| Network Analysis | OD Cost Matrix | Many-to-many network costs, detour ratio, desire lines (OD Routes adds the path geometries) |
| Network Analysis | OD Routes (Shortest Paths) | Shortest routing path lines, desire lines, k-nearest destinations |
| Network Analysis | Service Areas (Isochrones) | Exact trimmed isochrones (street buffer / concave / convex), straight-line circles + pedshed ratio |
| Network Analysis | Nearest Facility Allocation | Demand→facility assignment + facility load summary and path routes |
| Network Analysis | Link Criticality (Network Robustness) | Remove each segment over an OD demand → extra travel forced, demand severed, shortest-path usage; road-network vulnerability map |
| Network Analysis | Network Robustness (Bridges and Percolation) | Bridges, percolation under random failure and recalculated betweenness attack, robustness index R, global efficiency and its loss |
| Network Analysis | Dead-End Analysis | Cul-de-sac branches as whole streets: segment-level branch attribution, depth to the junction, dead-end ratios by node count and by network length |
| Centrality & Space Syntax | Network Centrality | Degree, closeness, harmonic, straightness, eigenvector, Brandes betweenness (nodes + edges) |
| Centrality & Space Syntax | Space Syntax (Segment Angular) | Angular integration & choice, NACH/NAIN per metric radius |
| Urban Morphology | Building Form Metrics | Area, IPQ, convexity, elongation, orientation, courtyards, shared walls… |
| Urban Morphology | Morphological Tessellation | Voronoi plot proxies around buildings (Fleischmann method) |
| Urban Morphology | Spacematrix Density | GSI / FSI / OSR / L per block + Spacematrix class |
| Urban Morphology | Street Network Morphology | Orientation entropy & order, meshedness, junction typology |
| Accessibility | Multi-Amenity Access Score | 15-minute-city composite over any amenity layers |
| Accessibility | Gravity Accessibility (Hansen and 2SFCA) | Cumulative opportunities, Hansen potential and E2SFCA supply per resident over six decay functions |
| Microclimate | Shadow Casting (DSM) | Building/terrain shadows for any date & time, embedded sun position |
| Microclimate | Sun Hours (DSM) | Hours of direct sun per cell over one day — right-to-light & sun audits |
| Microclimate | Solar Irradiation (DSM) | Clear-sky daily kWh/m²: shadow-aware beam + SVF-weighted diffuse |
| Microclimate | Annual Solar Potential (DSM) | Year-long clear-sky kWh/m²/yr from twelve representative-day sweeps, optional monthly raster — rooftop-PV & solar-access screening |
| Microclimate | Sky View Factor (DSM) | Visible-sky fraction per cell — heat island & canyon studies |
| Microclimate | Frontal Area Index | λf / λp wind-roughness grid (Grimmond & Oke) |
| Microclimate | Heat Island Risk Grid | Fixed-scale 0–100 UHI screening from buildings, green & water polygons |
| Plan Standards & QA | Land-Use Balance | Per-capita areas vs configurable standards, surplus/deficit |
| Plan Standards & QA | Facility Adequacy | Capacity + network distance in one check, utilization & coverage |
| Plan Standards & QA | Density Grid | Area-share value disaggregation to a grid, density per hectare |
| Reporting & Dashboard | Plan Performance Report (HTML) | One-file scorecard report: charts, balance bars, score map — inline SVG |
| Reporting & Dashboard | Scenario Compare (A/B) | Metric-by-metric diff of two plan snapshots with direction-aware winners + HTML report |
| Reporting & Dashboard | Scenario Ranking | Rank any number of scenario snapshots into a composite score using direction-aware, weighted normalisation |
| Reporting & Dashboard | Scenario Snapshot | Auto-detects PlanX output layers and captures the plan score metrics to a snapshot JSON |
| Reporting & Dashboard | Generate Demo City | Generates a deterministic synthetic city with streets, buildings, land use, POIs, facilities, demand, green, and a DSM |
| Reporting & Dashboard | Scenario Pipeline (LUTI-lite) | Chained CA growth → largest-remainder population growth allocation to newly developed cells → access & walkability evaluation |
| Walkability | Walkability Audit | Street-segment walk scores 0-100: intersections, mix, destinations, block length, slope |
| Walkability | Pedestrian Route Quality | Quality-weighted routes vs plain shortest: detour ratio, mean walk score, low-quality share |
| Walkability | Walking Slope Comfort | Elevation profiles from DEM, Tobler speed fwd/rev, slope comfort classes |
| Walkability | Street Environment Comfort | Scores segments 0-100 from comfort assets and barriers point layers + raster overlays |
| Transit | GTFS Import and Service Stats | Validated feed import: stops with departures/routes + route service summary |
| Transit | Transit Frequency Map | Departures per hour, mean headway and route counts per stop for a time window |
| Transit | Transit Travel-Time Access | Door-to-door walk+transit vs walk-only minutes per destination (RAPTOR, transfers) |
| Transit | Public Transport Accessibility Level (PTAL) | TfL PTAL bands 0–6b from GTFS and the street network, index split by mode |
| Visibility | Viewshed (DSM) | Line-of-sight sweep from observers: visibility count raster, heights + radius |
| Visibility | Isovist Field | Benedikt isovist measures on a point grid: area, radials, circularity, occlusivity |
| Visibility | Visual Exposure of Landmarks | Inverse viewshed of a landmark outline: who can see it, cell by cell |
| Population & Housing | Population Projection (Cohort-Component) | Leslie-matrix projection from an age-group rate table, per-step totals |
| Population & Housing | Housing Needs Assessment | Households + vacancy + losses + backlog → dwellings to deliver |
| Population & Housing | Residential Capacity | Parcel FAR arithmetic → buildable floorspace and dwelling units, district roll-up |
| Population & Housing | Areal Interpolation | Counts and rates between incompatible zone systems, area-weighted or dasymetric, with the mass balance reported |
| Population & Housing | Allocate Population Growth | Apportions a target population growth increment over parcels using largest-remainder allocation |
| Microclimate | Road Noise Screening | RLS-90-style emission + spreading + building screening → dB(A) grid, exposure bands |
| Microclimate | Road Emissions | Calculate segment emissions (g/km/day) from traffic volume and an emission factor |
| Microclimate | Air Quality Screening | Dispersion index grid, receiver index values and exposure bands with canyon effect |
| Green Infrastructure | Green Space Access | Park hierarchy (size-within-distance ladder) on network distances, coverage per class |
| Green Infrastructure | Landscape Metrics (FRAGSTATS) | Class and landscape pattern metrics: area, patches, edge, shape, core area, AI, CONTAG, SHDI |
| Green Infrastructure | Least-Cost Corridor | Cost distance, least-cost path and normalised corridor across a resistance raster |
| Green Infrastructure | Urban Green Connectivity | Patch components, Probability-of-Connectivity index, per-patch dPC importance |
| Cycling | Cycling Stress (LTS) | Segment LTS 1-4 from speed, lanes, AADT and cycling infrastructure, with editable thresholds |
| Cycling | Low-Stress Connectivity | LTS-filtered connected islands, low-stress length share and optional destination-reach population |
| Urban Growth | Land-Cover Change Analysis | Transition matrix + per-class gains/losses/persistence in hectares |
| Urban Growth | Urban Growth Simulation (CA) | Deterministic constrained cellular automaton → year-of-conversion raster |
| Urban Growth | Urban Sprawl Metrics | SDG 11.3.1 LCRPGR + patches, largest-patch share, edge density |
| Hazard Screening | Flow Accumulation | Fills DEM depressions, computes D8 flow direction and topological flow accumulation rasters |
| Hazard Screening | HAND and Inundation | Height Above Nearest Drainage (HAND) raster and binary inundation mask for a given depth |
| Hazard Screening | Flood Exposure | Intersects inundation mask with buildings and population to output counts and shares |
| Travel Demand | Trip Generation | Calculates production and attraction trip rates from population and jobs |
| Travel Demand | Gravity Distribution | Computes doubly constrained zone-to-zone travel demand matrix over network costs |
| Travel Demand | Mode Split | Splits OD flows into multiple mode shares and flows using a multinomial logit model |
| Travel Demand | Jobs-Housing Balance | Local and commute-shed jobs/workers ratios, balance index, Duncan dissimilarity |
| Travel Demand | Traffic Assignment (User Equilibrium) | BPR volume-delay, conjugate Frank-Wolfe / Frank-Wolfe / MSA / AON, v/c, LOS, delay, relative gap per iteration |
| Travel Demand | Parking Demand Estimator | Zone parking spaces from your own per-category rate table (dwelling unit / floor area / seat basis) |
| Travel Demand | Parking Supply-Demand Balance | Demanded spaces vs the spaces actually in reach (radius or network) → surplus or deficit per zone |
| Reporting & Dashboard | Batch Plan Auditor | One run chains the standard battery into a scenario snapshot + HTML report |
| Optimization | Facility Location Optimizer | Maximal coverage / p-median siting on the network + candidate screening |
| Optimization | Capacitated Facility Siting | Choose where to build facilities under capacity constraints and travel limits |
| Optimization | Capacitated Allocation | Nearest facility with free capacity, spill when full, uncovered when none in reach |
| Optimization | Land-Use Allocation Optimizer | Assign parcels to uses maximising suitability + compactness + adjacency under per-use area targets |
| Optimization | Land-Use Pareto Front | Sweep compactness weights → the non-dominated suitability-vs-compactness trade-off, its knee, and the chosen plan |
| Equity | Accessibility Equity | Population-weighted Gini, Theil between/within decomposition, P90/P10, access-poverty share |
| Equity | Inequality Curves (Lorenz & Atkinson) | Exportable Lorenz/concentration curve + Gini + Atkinson index at chosen inequality aversion |
| Equity | Demographic Equity Cross-Tabs | Value classes × subgroup representation ratios, per-group stats + Duncan dissimilarity |
| Seismic Risk | Ground Motion Scenario | PGA, PGV and any spectral accelerations at every site from magnitude, distance and site terms (Akkar, Sandıkkaya & Bommer 2014) |
| Seismic Risk | Seismic Collapse and Debris Spread (Monte Carlo) | Hazus fragility curves → per-building damage-state probabilities, debris volume and mass, and the corridors left open |
| Seismic Risk | Seismic Human Impact (Casualties and Shelter) | Hazus Sections 12 and 13 → expected casualties at four severities, unhoused households and public-shelter demand |
| Seismic Risk | Liquefaction Screening | Zhu et al. (2015) regression or Hazus susceptibility categories → liquefaction probability and expected settlement |
| Seismic Risk | Coseismic Landslide Screening | Newmark displacement after Jibson (2007) from critical acceleration, shaking and magnitude |

Methodology notes and the release roadmap live in [`docs/ROADMAP.md`](docs/ROADMAP.md).

## 🧩 Part of the PlanX ecosystem

PlanX belongs to an open-source QGIS ecosystem for urban planning by the same author:

| Planning & analysis | CAD & production | 3D & visualization |
|---|---|---|
| [PlanX](https://github.com/YusufEminoglu/PlanX) — urban analytics studio | [CAD Drafting Toolset](https://github.com/YusufEminoglu/PlanX-CAD) — drafting, measurement, road platforms | [3D City Studio](https://github.com/YusufEminoglu/planx_3d_city) — QGIS to Three.js city viewer |
| [GeoStats Lab](https://github.com/YusufEminoglu/planx_geostats) — spatial statistics | [EasyFillet](https://github.com/YusufEminoglu/EasyFillet) — tangent-arc fillet | [3D OSM Model](https://github.com/YusufEminoglu/osm_3d_model) — OSM to a 3D city in the browser |
| [MCDA Suitability Lab](https://github.com/YusufEminoglu/planx_suitability_lab) — raster MCDA | [Settlement Planning Toolset](https://github.com/YusufEminoglu/PlanX-Settlement) — block-to-parcel settlement plans | [OSM Quick 3D](https://github.com/YusufEminoglu/osm_quick_3d) — OSM to native QGIS 3D |
| [DataCube Lab](https://github.com/YusufEminoglu/planx_datacube) — space-time data cubes | [UIP Zoning Plan Toolset](https://github.com/YusufEminoglu/PlanX-UIP) — Turkish implementation plans | [Urban Procedural 3D Studio](https://github.com/YusufEminoglu/planx_urban_procedural_3d) — parametric zoning lab |
| [Urban Resilience Lab](https://github.com/YusufEminoglu/planx_urban_resilience) — seismic, flood, heat and social vulnerability | [ParcelFlux](https://github.com/YusufEminoglu/parcelflux) — parcel subdivision | [02CartoLab](https://github.com/YusufEminoglu/zero2cartolab) — thematic maps and print layouts |

## 🤝 Contributing & support

- Bugs and requests: [GitHub issues](https://github.com/YusufEminoglu/PlanX/issues)
- Source: [GitHub](https://github.com/YusufEminoglu/PlanX), mirrored on [GitLab](https://gitlab.com/geophilo1/planx)
- Changes: [CHANGELOG.md](CHANGELOG.md)
- Before a pull request: `py -3 tests/test_engine.py` and `py -3 tests/smoke_provider_catalog.py` (no QGIS needed). The catalog gates that read the reference manual are skipped with a message unless `GEOPHILO_MANUALS` names the folder holding `planx/PLANX_REFERENCE_MANUAL.html`.

## 📜 License & author

GPL-3.0-or-later © Geophilo ([GitHub](https://github.com/YusufEminoglu)). To cite PlanX, use [CITATION.cff](CITATION.cff).

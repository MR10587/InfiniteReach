# InfiniteReach

## Flood-aware routing MVP

`scripts/route_blessem.py` compares a shortest-distance route with a flood-risk-aware
alternative from a fixed emergency station to an operator-supplied incident location.
It uses only the existing raster, road GeoJSON files and OSMnx cache in this repository.

### Run

From the repository root (Windows PowerShell):

```powershell
$env:MPLBACKEND = "Agg"
.venv/Scripts/python.exe scripts/route_blessem.py `
  --incident-lat 50.8112653 --incident-lon 6.8061439
```

The incident coordinate above is **a test value taken from an existing graph node**
(node `1195819685`, flood mask value `1`); it is not a verified real emergency incident.
It was selected from the flood-affected road set because the default risk weight makes the
risk-aware route differ from the shortest route. Replace it with the operator's incident
latitude/longitude.

The fixed start station is configured in `config.json` (Feuerwehr Erftstadt –
Löschgruppe Liblar). The script verifies it is inside the raster, outside the flood
mask, and close enough to the road graph before routing; it does not geocode at runtime.

### Parameters

- `--incident-lat`, `--incident-lon`: required WGS84 incident coordinate.
- `--risk-weight`: default `1.0`; `cost = length_m * (1 + risk_weight * flood_fraction)`.
- `--unknown-risk-fallback`: default `1.0`; conservative flood fraction for edges with
  no analysis record, never silently `0`.
- `--max-snap-distance-m`: default `100.0`; rejects locations too far from the road network.
- `--output-dir`: default `outputs/`; all generated files for the run are written here. The
  directory is created if needed. Input files are still resolved from the repository root.
- `--json-summary`: optional JSON summary path; relative paths are repository-root-relative.

Defaults for routing parameters live in the `defaults` section of `config.json`.

### Outputs

- `outputs/shortest_route.geojson`
- `outputs/risk_aware_route.geojson`
- `outputs/route_comparison.png`

Route GeoJSON uses EPSG:4326 `[lon, lat]` coordinates. Properties include original and
snapped coordinates, snap distances, total distance, length-weighted flood exposure,
nonzero-exposure edge count, and fallback-edge count. The map uses a non-interactive
Matplotlib backend and includes a legend.

### Limitations

- Flood exposure is the share of sampled centerline points in flood class `1`, not an
  exact flooded length. It does **not** prove a road is closed, safe, or passable.
- Missing risk uses the conservative fallback, which can overstate exposure.
- The graph is reconstructed only from OSM ways present in `roads.geojson`; 378 cached
  ways outside that analyzed set are excluded.
- Parallel edges are supported; where one OSM way ID has several risk values, the
  maximum is used.
- The incident may be inside the flood area; it is still snapped to the nearest graph
  node within the maximum snap distance. No device GPS is used.

### Road analysis sampling

`scripts/analyze_roads.py` samples centerlines against the flood raster.

```powershell
.venv/Scripts/python.exe -B scripts/analyze_roads.py --sample-interval 0.10 `
  --output outputs/experiments/roads_analysis_0.10.geojson
```

- `--sample-interval`: default `0.25` metres; must be positive.
- `--output`: default `outputs/roads_analysis.geojson`; relative paths resolve from the
  repository root and parent directories are created automatically.

Outputs record the interval as `metadata.sample_interval_m` and as
`properties.sample_interval_m` on every analyzed feature. The sampling loop and
`flooded_fraction = flooded_samples / total_samples` formula are unchanged.

A controlled 0.25 m vs 0.10 m comparison can be reproduced with:

```powershell
.venv/Scripts/python.exe -B scripts/compare_sampling_intervals.py
```

It writes both analyses into separate directories under
`outputs/sampling_experiment/` and a JSON report to
`outputs/sampling_experiment/sampling_comparison.json`. It verifies that the baseline
`outputs/roads_analysis.geojson` is unchanged.

### Road-width-aware analysis

`scripts/analyze_road_widths.py` is an independent module. It reads the existing
centerline analysis, copies every original and centerline property unchanged, and writes
only a separate output file.

```powershell
.venv/Scripts/python.exe -B scripts/analyze_road_widths.py `
  --output outputs/width_experiment/roads_width_analysis.geojson
```

- Default output: `outputs/roads_width_analysis.geojson`; relative paths resolve from the
  repository root.
- `--roads-analysis` and `--raster` override the existing inputs.
- The script refuses to write to `outputs/roads.geojson` or `outputs/roads_analysis.geojson`.

Width priority:

1. scalar `width:carriageway`
2. scalar `width`
3. scalar positive integer `lanes` × documented class lane-width estimate
4. documented highway-class fallback estimate, table version `v1`
5. `UNKNOWN_WIDTH`

List-valued `width` or `lanes` tags are ambiguous and are never silently selected. They are
recorded in `width_parse_reason`, then resolution continues to the next valid source.

Every feature includes `road_width_m`, `width_source`, `width_is_estimate`,
`width_confidence`, `width_parse_reason`, and `width_fallback_table_version`, plus
`buffer_flooded_cells`, `buffer_total_cells`, `buffer_flooded_fraction`, and
`buffer_flood_status`.

Buffers are built around centerlines in EPSG:25832 and rasterized with
`all_touched=False`. Only valid raster cells inside the clipped per-feature window count
toward the denominator; nodata and out-of-bounds cells are excluded.

Fallback table `v1` — **estimates, not measured widths**:

| highway | fallback m | highway | fallback m |
|---|---:|---|---:|
| motorway | 14 | motorway_link | 6 |
| primary | 11 | primary_link | 8 |
| secondary | 9 | secondary_link | 7 |
| tertiary | 8 | tertiary_link | 6 |
| residential | 7 | living_street | 5 |
| unclassified | 6 | — | — |

Lane-width estimates are: motorway `3.75 m`, motorway_link `3.5 m`, primary/primary_link/
secondary/secondary_link `3.5 m`, tertiary/tertiary_link `3.25 m`, and residential/
living_street/unclassified `3.0 m`.

Assumptions and limitations:

- Buffer width approximates paved carriageway around the centerline, excluding verges and
  sidewalks.
- Class and lanes widths are planning estimates; `width:carriageway` and scalar `width` are
  treated as tag-based values, not verified measurements.
- Motorway and `_link` classes are especially uncertain because carriageway topology and
  tapers vary. `living_street`, `residential`, and `unclassified` can be misleading for the
  same reason.
- Features are not unique physical roads: opposite-direction geometry pairs exist. The CLI
  and comparison report feature-level and deduplicated geometry-level counts separately.
- Buffer flood share is a sampled indicator from a binary historical mask. It does **not**
  prove a road is closed, safe, unsafe, or passable.

A controlled experiment can be reproduced with:

```powershell
.venv/Scripts/python.exe -B scripts/compare_width_analysis.py
```

It writes into `outputs/width_experiment/` and verifies that baseline hashes are unchanged.

### Risk-weight experiment

`scripts/risk_weight_experiment.py` runs the existing graph/routing functions across
`0, 0.01, 0.025, 0.05, 0.075, 0.085, 0.09, 0.1, 0.2, 0.5, 1.0`. It writes only
`risk_weight_results.csv` into `--output-dir` (default `outputs/risk_weight_experiment/`),
does not render maps, and does not overwrite the default route files.

```powershell
.venv/Scripts/python.exe -B scripts/risk_weight_experiment.py
```

The CSV includes a `route_changed_from_previous` column. Weighted flood exposure there is
also `sum(edge_length * flood_fraction)`, not confirmed flooded road length or safety.

### Historical operations dashboard

`frontend/` is a static React + TypeScript operations view of the generated outputs. It is a
historical simulation viewer, not a live dispatch system and not a backend API. The map uses
OpenStreetMap tiles plus locally derived data; no API keys or runtime geocoding are needed.

One-time setup on a new clone, from the repository root (Node.js 20.19+ or 22.12+ required):

```powershell
.\setup-dashboard.ps1
# or prepare the data and immediately start the local dev server:
.\setup-dashboard.ps1 -Start
```

The script resolves all paths relative to itself, checks that `.venv/Scripts/python.exe`
exists, runs the two Python generators, installs npm dependencies only when
`frontend/package.json`, `frontend/package-lock.json`, or `node_modules/.package-lock.json`
indicate they are out of date, and runs `prepare:data`. It stops immediately if any native
command fails; with `-Start`, the dev server stays in the foreground until Ctrl+C. Re-run it
whenever the upstream outputs, raster, or routing defaults change.

Manual equivalent, if you prefer to run each step yourself:

```powershell
.venv/Scripts/python.exe -B scripts/build_flood_overlay.py
.venv/Scripts/python.exe -B scripts/build_routing_graph.py
cd frontend
npm install
npm run prepare:data
```

`build_flood_overlay.py` reads the untouched binary mask GeoTIFF and writes a downsampled
transparent PNG plus WGS84 raster and flooded-pixel bounds into `frontend/public/data/`.
`build_routing_graph.py`
exports the existing OSM-cache graph, edge directions, risk values and precomputed costs to
`frontend/public/data/routing_graph.json` so the browser can reroute without a backend.
`prepare:data` validates and copies the generated config, road analysis, route files, routing
graph, and optional width analysis, then writes `dataset_manifest.json` with checksums. Re-run
these steps whenever the upstream outputs or routing defaults change.

Run locally:

```powershell
npm run dev
# or, for a production build:
npm run build
npm run preview -- --host 127.0.0.1 --port 4173
```

The dashboard provides map-first layer toggles, tooltips and popups, road-selection
highlighting, zoom-to station/incident/flood area, an incident and dataset panel, route
metrics and comparison, and road inspection with flood and width indicators. The map opens on
the historical flooded extent rather than the whole OSM world, and panning is constrained to
the raster coverage when the overlay is available. Clicking the map
relocates the incident: the point is checked against the raster extent, snapped to the nearest
graph node within the configured maximum distance, and both routes are recomputed in the
browser from the exported graph using the same precomputed costs and routing parameters. The
incident marker, route geometry, panels and map extent update immediately. A reset control
restores the generated test scenario.

Coordinate handling:

- `roads_analysis.geojson` coordinates are EPSG:25832 even though the file has no `crs`
  member. The frontend declares the CRS explicitly and projects road lines to EPSG:4326 in
  the browser.
- Route files declare EPSG:4326 and are already `[lon, lat]`.
- The flood overlay PNG is derived with its raster and flooded-pixel bounds transformed to
  EPSG:4326. The viewport uses the flooded-pixel bounds for the default flood-area view.

Initial metrics are read from the generated files; browser reroutes compute metrics from the
exported graph instead of substituting estimates. Width fields use the separate width-analysis
output when available, and label
OSM tags versus lane/class estimates. If that optional file is absent, width fields are hidden
and the interface reports that width analysis is unavailable. Flood share remains sampled
centerline or buffer exposure, not proof of closure, safety, or passability. Browser
reroutes are in-memory only and never overwrite the generated GeoJSON files. Flood class for a
clicked point is an approximate nearest-cell sample from the downsampled overlay derived from
the historical mask; if the overlay is unavailable, the UI reports it as unavailable rather
than inventing a value.
Risk-weight changes still require the Python routing script and remain disabled in the viewer.

### Tests

```powershell
.venv/Scripts/python.exe -B -m unittest discover -s tests -v
```

Tests cover zero risk weight, determinism, raster/snap validation errors, disconnected
synthetic graphs, output-directory isolation, JSON summary structure, and GeoJSON CRS.

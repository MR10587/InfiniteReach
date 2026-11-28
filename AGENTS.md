# AGENTS.md

## Layout / commands
- `SPEC.md` (uppercase) is the spec. `config.json` holds the verified emergency station and routing defaults; `README.md` documents the router. No manifest, test suite, CI config, or `opencode.json` exists.
- Run scripts from the repo root with `.venv/Scripts/python.exe`; every path in `scripts/` is repo-root-relative. Installed deps include rasterio, geopandas, osmnx, networkx, shapely, pyproj, matplotlib, numpy.
- `preview_mask.py`, `preview_roads.py`, and `visualize_risk.py` end with `plt.show()`; set `MPLBACKEND=Agg` or remove that call for headless runs.

## Data / CRS
- `data/ortho_blessem_20210718_mask_v.01.24.tif`: 1-band `int16`, **EPSG:25832**, 0.145619 m/px, bounds X `341908–347107`, Y `5628834–5633859`; `1` = flood, `0` = no flood.
- `outputs/roads.geojson`: 2,159 LineStrings, EPSG:25832 declared via a legacy `crs` member. Properties include `osmid` (int or list), `oneway`, `reversed`, `length`, `highway`. **No OSM node IDs and no `u`/`v`/`key` fields**; ~934 duplicate/opposite-direction geometry pairs.
- `outputs/roads_analysis.geojson`: 2,135 features (24 fewer than `roads.geojson`), adds `flooded_samples`, `total_samples`, `flooded_fraction`, `flood_status`; 22 affected. **Has no `crs` member despite EPSG:25832 coordinates** — readers will assume WGS84; declare/handle CRS explicitly. Newer runs also add `metadata.sample_interval_m` and per-feature `properties.sample_interval_m` (default `0.25`). `scripts/analyze_roads.py` has `--sample-interval` and root-relative `--output`; `scripts/compare_sampling_intervals.py` runs 0.25/0.10 into separate dirs under `outputs/sampling_experiment/` without touching the baseline.
- `cache/<hash>.json` is a tracked OSMnx/Overpass cache: 6,277 nodes with IDs + lat/lon, 1,423 ways with `nodes` ID lists. All road/analysis way IDs are present and endpoints match after projecting to EPSG:25832. This is the only existing source of node IDs for a routable graph; `roads.geojson` alone is not enough. Check `git status` before regenerating it via `download_roads.py`.

## Routing constraints
- Start is fixed: Feuerwehr Erftstadt – Löschgruppe Liblar, verified via Nominatim/OSM way `88903954` (lat `50.8018630`, lon `6.8165188`) and stored in `config.json`; never geocode or hardcode estimates in the router.
- Reject the station if it is outside raster coverage or intersects flood class `1`. Snap only to graph nodes incident to at least one road edge; reject either endpoint if its snap exceeds `max_snap_distance_m`. The incident may be in a flooded area; report original→snapped distances and preserve original coordinates for display.
- CLI inputs are incident lat/lon only (`--incident-lat`, `--incident-lon`); base comes from config. Defaults: `risk_weight=1.0`, `unknown_risk_fallback=1.0`, `max_snap_distance_m=100.0`.
- Build a directed NetworkX `MultiDiGraph` from cache node IDs/way sequences; honor `oneway`/`reversed` (OSM tag wins on conflict). Join flood risk by `osmid`: max for conflicts, conservative fallback for unmatched edges (22 road features lack any analysis way ID; 24-feature count gap). `flood_fraction` is a sampled centerline share, not proof of closure or safety.
- Project to/from EPSG:25832 for snapping, raster sampling, and saving; route GeoJSON is EPSG:4326 `[lon, lat]`. Do not invent coordinates or download data.

## Implementation entrypoint
- `scripts/route_blessem.py` writes `shortest_route.geojson`, `risk_aware_route.geojson`, `route_comparison.png` (Agg backend, legend) into `--output-dir` (default `outputs/`); optional `--json-summary` writes a machine-readable summary. Run from repo root with `.venv/Scripts/python.exe` and `--incident-lat`/`--incident-lon`.
- `scripts/risk_weight_experiment.py` reuses the router functions for a weight sweep and writes only a CSV into its own `--output-dir`; it never renders maps or overwrites default outputs. Run tests with `.venv/Scripts/python.exe -B -m unittest discover -s tests -v`.

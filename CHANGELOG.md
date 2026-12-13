# Changelog

## 1.2.0 (2026-12-11)

Added

- present/poster_cities.py: bridges poster key under the subtitle (over water / over a road / other,
  dot size = fewer → more routes, rivers), in neutral ink; bridges.legend, legend_y_in, legend_size, legend_ncol.

- present/poster_cities.py: subject bridges (faint streets, rivers, bridge dots by rank within each city,
  symbols as on the city bridge maps; counts beside each circle); subjects/--subject; read from each
  city's bridge_groups_<ID>.csv; warns when a city's bridge colour is close to the water.
- config/poster_cities.yaml: subjects, bridges: block, Tegucigalpa bridge_color_light.

- present/viewer.py: bridge layer uses the bridge_names names (same as the bridge map); adds name source
  and OSM street name per bridge; unmatched corrections reported as warnings.
- viewer_template/app.js: bridge popup shows "Street in OSM" and "Name from".
- present/bridge_names.py (new): one name per physical bridge — corrections CSV (osm_id, required source)
  > bridge:name > 'Puente…' OSM names > "Bridge on <street>" > "Unnamed bridge"; name_source and
  osm_name written to bridge_groups_<ID>.csv; unused corrections reported in provenance.
- present/bridges.py: group_bridges names bridges through bridge_names (optional prov argument).
- config/names/bridge_names_TGU.csv (new): El Chile, Carías, Soberanía Nacional, Mallol.
- La Ceiba: `config/cities/CEB.yaml` (stage 0: La Ceiba municipality, HN0101, + 5 km buffer;
  k = 2000, seed 42, PageRank and eigenvector off) and `config/present_CEB.yaml` (zones
  `HND.001.001`; places from Wikipedia, sources in `places.source`).
- `scripts/present/make_sea.py` (v1.0.0): a sea polygon for a coastal city = a box around the
  analysis polygon (+ `--margin_km`, default 20) minus the land (`--land`: the COD-AB adm0 or
  adm2, several files allowed). Writes a GeoPackage and a provenance JSON (input hashes, method,
  share of the frame that is sea). For coastal frames only: next to a land border the neighbour
  must be given as `--land` too.
- Sea on the website: `viewer.py` writes `sea.geojson` (simplified, `viewer.sea_simplify_m`,
  default 30 m; `viewer.sea_margin_km`, default 30 km beyond the map) from `viewer.sea` or, by
  default, from the `kind: area` entries of `bridges.water`, so the viewer and the bridge map
  show the same sea. `app.js` draws it in its own pane under every street layer and recolours
  it with the theme (`viewer.sea_colors: {light, dark}`; defaults `#dfe4e2` / `#0e1622`).
- Cities poster (`poster_cities.py`):
  - `sea:` per city: the sea polygon, cut to the circle and drawn under the streets
    (`sea_light` / `sea_dark` for the colour; defaults as in the viewer). Hash and share of the
    circle recorded; a missing file is a warning, not an error.
  - `features:` per city: names of natural features (mountains, the sea), quiet letter-spaced
    italic, optional `rotation`, `size`, `color`. A name at or past the circle edge is reported
    with its distance from the centre.
  - Titles follow the city list: `{n}`, `{n_word}` (Two, Three, Four…), `{city_word}` (City /
    Cities) and `{cities}` ("A, B, C and D"; `cities_join` for another word, e.g. "y").
    Defaults: "{n_word} {city_word}, Many Paths" and "Street network centrality of {cities}";
    `false` = none. The titles used are recorded in the provenance.
  - `terrain:` per city (optional, off unless set): soft relief from a local DEM, one GeoTIFF or
    a list of tiles (e.g. two Copernicus GLO-30 tiles across 88°W), cut to the circle; only
    slopes are shaded, flat ground stays the colour of the paper. `terrain.origin` (name, url)
    is required and recorded with the tile hashes. New module `scripts/present/terrain.py`.
- Sea on the city posters (`poster.py`): the same water areas as the bridge map (`kind: area`
  entries of `bridges.water`, or `poster.sea`), drawn under every street and cut to the circle;
  colour `poster.sea_color`, else `#dfe4e2` / `#0e1622` by background (as the cities poster and
  the viewer); `poster.sea: false` turns it off for one city. Recorded as `poster_sea_<n>`.
- City posters and bridge map (`poster.py`): `places.items[].label_offset_km: [east, north]`
  (or one value for all under `places:`) moves a town name off its point, with a dot at the
  town and a thin leader line, so the name no longer covers the centre. If the offset puts the
  name outside the map or on another label, the run warns and leaves it out.
- `environment.yml`: `rasterio` (conda-forge), for the optional terrain.

Changed
- Bridge map: water areas (`bridges.water`, `kind: area`) are drawn under the streets
  (`bridges.water_area_alpha`, default 0.35); before, they covered them.
- Bridge map: with `bridge_color: auto`, the bridge colour must now also differ in hue from the
  water (at least `bridges.water_hue_gap_deg`, default 45°). Before, a blue palette gave blue
  bridges on blue rivers and sea. If every palette colour is water-coloured, the hue opposite
  the water is used (e.g. amber against blue), with its lightness moved until readable
  (`min_contrast`, default 3:1). Maps without water keep the old rule; the hue gap to the water
  is recorded in the provenance (`bridges_color`).
- Presentation stage version 1.19.0 (`scripts/present/prov.py`).

Notes
- The sea follows the COD-AB coastline (generalised): at piers and river mouths it may not
  match the OSM streets exactly. A bridge within `bridges.water_tol_m` (150 m) of the shore
  counts as "over water".
- The multi-city poster is published without terrain (minimalist style); `terrain:` stays
  available for single maps.

## 1.1.0 (2026-12-11)

Added
- Comayagua: `config/cities/CMY.yaml` (stage 0: Comayagua municipality, HN0301, + 5 km
  buffer; same Honduras snapshot 2026-06-19 and the same osmium filter as SPS and TGU) and
  `config/present_CMY.yaml` (posters, bridge map, viewer; places from Wikipedia/GeoNames,
  sources in `places.source`).
- `environment.yml`: one conda environment for the whole project (`networks`, conda-forge only,
  same on macOS, Linux and Windows, osmium-tool included). README Quick start now begins with
  creating and activating it, and warns against running in conda `base`.
- `scripts/SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2.py` (v2.0) is now part of the repository.
  It was written in the author's earlier transport project and is included unchanged; stage 0
  calls it and records its SHA-256 in the provenance.
- `assets/logo_mono.png` and `assets/logo_on_dark.png` (signature logo) are now in the
  repository, so posters made from a fresh clone carry the logo.
- `scripts/present/logo.py`: one rule for the signature logo on every poster. On a dark
  background `signature.logo_dark` is used as is; without it (or if that file is missing) the
  mono logo is redrawn in the ink colour. Reads grey, grey + alpha, RGB and RGBA PNGs; without
  transparency, dark pixels are the logo and light pixels the paper. The run prints which
  logo was used and why.
- `poster_cities.yaml`: `layout: vertical` (default `horizontal`). One row per city, circle on
  one side and the name block on the other; `alternate: true` zig-zags the circles. The width
  stays fixed and the poster grows downwards with each city (`row_in`, default 0.46 × width;
  `header_in`, `footer_in`, `circle_frac`). Header, footer and logo sit at fixed distances from
  the edges; the name block is spaced in points, so it reads the same at any height.
  `footer_size` sets the footer text size. The layout is recorded in the provenance.

Changed
- `poster.py` (city posters and bridge map) uses `logo.py`; the dark-theme recolouring now
  works for every PNG layout (before, only RGBA logos were recoloured).
- `poster_cities.py`: the logo follows the same rule as the city posters (before, the mono
  logo was drawn dark on the dark theme and could not be seen). When every city uses the same
  OSM snapshot, the footer names it once ("snapshot 2026-06-19 for all 3 cities").
- Presentation stage version 1.18.0 (`scripts/present/prov.py`).

Notes
- BASELINE_V2 builds a MultiGraph: with `baseline.eigenvector: true` it prints "Eigenvector
  centrality failed: not implemented for multigraph type" and goes on without it.
- Sampling differs by city: San Pedro Sula k = 2000, Tegucigalpa k = 500, Comayagua k = TO FILL IN
  (from `network_metadata_CMY.json`). Classes are computed within each city, so cities are
  compared by class, not by value.
- Comayagua: 43 connected components; centrality is computed on the largest (9,696 of 10,565
  nodes, 91.8 %).

## 1.0.0

First release: stage 0 runner (`scripts/extract/`), presentation stage (`scripts/present/`),
San Pedro Sula metro and Tegucigalpa configs, combined viewer (`site/`).

# Changelog

## 1.4.0 (2026-12-15)

Added

- present/bridge_names.py: `approach_streets()` — when a bridge piece carries no street name
  (mappers often tag only `bridge=yes` on the split piece), the name of the roads touching its
  ends is used: one name when they agree, "Calle A / Calle B" for a bridge between two streets,
  none (and a warning) for more than two. Written to `street_inferred`, `street_from` (osm |
  approach | none); `osm_name` keeps what OSM had. A nameless bridge with a known street becomes
  "Bridge on {street}".
- present/bridge_names.py: `road_names()` — an unnamed bridge that does not cross water is
  described by the street underneath: "{street} sobre {road}" or "Puente sin nombre sobre {road}",
  from the network's own non-bridge edges. Only a street that crosses the bridge in plan view
  counts (approach ramps touching its ends never do). Columns `road_name`, `road_name_from`
  (name | none); bridges with nothing named underneath are listed in a warning. Config:
  `road_label`, `road_label_no_street`, `road_name_fields` (default key, name, ref).
- present/bridge_names.py: `write_review()` — provisional bridge names table, one row per bridge
  (utf-8-sig): osm_id (every piece), city, street, street_from, crossing, crossing_type,
  label_now, name_source, in_run, and empty `proposed_name`, `source`, `note` for a reviewer.
  Bridges without a name of their own come first, by betweenness. Rows are matched by osm_id, so
  filled-in names survive every rerun; rows whose bridge left the network stay as `in_run = no`.
  Config: `bridges.names.review` (path). Pointing `bridges.names.corrections` at the same file
  makes the filled rows corrections (`load_corrections` accepts `proposed_name` and several
  osm_ids per row).
- present/poster_cities.py: streets poster key, one row: ROUTES ALONG THE STREET, fewer routes
  ── … ━━ more routes, the classes as lines with the widths and fading of the circles, in neutral
  ink. Config: `legend` (false = off), `legend_label`, `legend_low`, `legend_high`,
  `legend_size`, `legend_line_scale` (default 2), `legend_y_in`.
- present/poster_cities.py: footer says what the routes run on: "Network: streets cars can use
  (OpenStreetMap drivable roads); footways, paths and steps are not included". Config
  `network_note` (text, or false = off); recorded in the provenance.
- present/poster_cities.py: "How to cite" line in the footer, built from the repo's
  `CITATION.cff` (authors, year, title, version, DOI) or from `cite:`; `cite: false` = off; a
  missing CITATION.cff is a warning, not an error.
- SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2.py (2.0 → 2.1): `--exclude_ways` — a CSV of OSM way ids
  (osm_id, reason, source; note optional) left out of the graph before centrality. Each exclusion,
  with its former highway class, reason, source and the file's SHA-256, is written to
  `network_metadata_<LABEL>.json` and `network_summary_<LABEL>.csv`, so it ships with the dataset.
  Listed ids not in the input are reported. Without the option the output is identical to 2.0.
- extract/baseline.py: `baseline.exclude` in the city config is passed to BASELINE_V2 as
  `--exclude_ways` (the file must exist).
- catalogs/network/exclude_ways_SPS_METRO.csv (new): way 1285978031, a narrow pedestrian bridge
  (Puente peatonal) tagged as a road in the 2026-06-19 snapshot; it ranked #9 among SPS bridges
  and pulled shortest routes onto nearby streets. Fixed in OSM (highway=path); the row can go
  once a newer snapshot is used.

Changed

- present/bridges.py: `crossings_and_names()` runs `approach_streets` → `water_names` →
  `road_names` → `unique_labels` → `write_review` (when `bridges.names.review` is set); the
  bridge map and the viewer still share it, so both show the same names.
- present/bridge_names.py: descriptive labels no longer read as real names. "aka Puente {street}
  sobre {water}" is now "{street} sobre {water}" (e.g. "Bulevar del Este sobre Río
  Chamelecón"): no "aka", no "Puente" prefix. `name_source` stays `aka`, so filters and the
  viewer are unchanged. Unnamed water reads as Spanish with an article ("sobre un drenaje";
  `water_types`: un río, una quebrada, un canal, un drenaje, una zanja, un cuerpo de agua).
- present/graphs.py: chart labels wrap onto two lines instead of being cut (font 7 when any
  label wraps; a trailing "(City)" stays on one line; only text past two lines gets "…").
  Descriptive labels (`name_source = aka`) and labels whose street came from the approaches are
  italic. X axis starts at 0 with 5 % headroom.
- present/poster_cities.py: bridges poster key in two aligned rows, each with its own label:
  WHAT IT CROSSES (water · a road · other · rivers) and DOT SIZE (fewer → more routes); larger
  text (`bridges.legend_size` default 0.55 × name size, was 0.4); brighter "other" dot on the map
  and in the key (`other_strength` 0.75, was 0.6). Vertical posters get more header room
  (`header_in` 2.9 bridges, 2.6 streets).
- present/poster_cities.py: grey text (coordinates, city notes, footer, signature) is used only
  where it reaches 4.5:1 contrast (WCAG AA), otherwise moved toward the ink just enough. Dark
  theme unchanged (5.4:1); light theme grey was 3.5:1. City-block small text and footer larger.
- Presentation stage version TO FILL IN (`scripts/present/prov.py`).

Fixed

- present/bridge_names.py: a street value that is only a road ref number ("2822") is no longer
  used as a street name in labels ("Puente 2822"); it stays in `osm_name`. Config
  `street_not_name` (regex list, default `["\\d+"]`).
- present/bridge_names.py: bridges that cross water with no water feature within `tol_m` get
  `water_name_from = none` (as documented) and are listed in a warning, instead of falling
  silently to "Unnamed bridge".
- present/graphs.py: removed a duplicated `set_yticks` call.

Notes

- If a city config overrides `bridges.names.water_label` with the old "aka Puente …" text, the
  override wins: remove or update it.
- San Pedro Sula has no bridge-name corrections yet (no source found); names come from
  OpenStreetMap or are descriptive until the review table is filled in.
- The SPS footbridge exclusion needs the SPS network rebuilt (BASELINE_V2 2.1 on the v1.1 XML,
  same snapshot, filter, k and seed): a new dataset version, SPS v1.2.

## 1.3.0 (2026-12-14)

Added

- present/bridge_names.py: `water_names()` — unnamed bridges that cross water (rule "fallback" or
  "unnamed") get a descriptive label from the street and the water below, e.g.
  "aka Puente Avenida Juan Pablo II sobre Río Choluteca". A named water feature within
  `bridges.water_tol_m` is preferred to a closer unnamed one; with no name, the OSM `waterway` type
  is used ("aka Puente Calle 5 sobre quebrada"). New `name_source` = `aka`; columns `water_name`
  and `water_name_from` (name | type) in bridge_groups_<ID>.csv. Corrections, bridge:name and
  "Puente …" OSM names are never replaced. `aka` labels are descriptive only and are not written to
  OpenStreetMap. Config: `bridges.names.water_label`, `water_label_no_street`, `water_name_fields`,
  `water_type_field`, `water_types`, `water_type_other`; `water_label: false` turns it off.
- present/bridges.py: `crossings_and_names()` (crossing type, then aka labels, then unique labels) and
  `unique_labels()`, shared by the bridge map and the viewer so both show the same names.
- present/poster.py: `poster.text` — size, colour, weight and style of the title, subtitle,
  how-to-read line and footer (stats, credits, signature) in the config instead of the code.
  Colour from the theme: ink | muted | palette:N (N-th class colour, -1 = last) | a colour, made
  lighter or darker with {from: <colour>, lighter|darker: 0..1}, or {light, dark} by background.
  `bridges.text` overrides it on the bridge map. Defaults keep the previous look.
- present/poster.py: `theme(pc, palette)` — the theme's background, ink, muted, buffer and accent
  take the same colour forms, e.g. `background: {from: palette:1, darker: 0.7}`, so the whole poster
  can be built from one palette.
- present/palette.py: `resolve_color()` — all colour specs in one place (palette:N, lighter, darker,
  {light, dark}); clear error for an unknown colour or a palette index out of range. poster.py and
  poster_cities.py call it from here.
- config/present_TEMPLATE.yaml: `poster.text` and the new `bridges.names` keys.
- present/poster_cities.py: `title_color`, `subtitle_color` and `footer_color` take the same colour
  forms; here `palette:N` is the N-th city's colour for the theme (palette:1 = first city), so text
  can match a city. Sizes stay `title_size`, `subtitle_size`, `footer_size`.
- config/poster_cities.yaml: title, subtitle and footer size and colour written out, with examples.

Changed

- present/viewer.py: bridge layer uses `crossings_and_names()`, so the popup shows the aka labels;
  theme backgrounds given as palette colours are resolved the same way as on the posters.
- present/graphs.py, present/palette.py: pass the palette to `theme()`, so charts and the palette
  check use the same background as the poster.
- present/prov.py: SCRIPT_VERSION 1.18.0.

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

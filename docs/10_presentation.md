# Step 10 — Presentation (layers, gaps, graphs, poster, viewer)

Turns the Step 0 network into what gets published. **Code is not edited between cities;
everything that changes lives in the config.**

## Where to stand

Project root, `sdg9-accesibility/`:

```bash
cd /Users/yani_1/Documents/sdg9-accesibility
python scripts/present/present.py --config config/present_SPS_METRO.yaml
```

Skip steps while iterating: `--skip poster viewer` (choices: enrich, graphs, poster, viewer, export).

## Requirements

Python 3.10+ with `geopandas`, `pyogrio`, `shapely`, `pyproj`, `pandas`, `numpy`,
`matplotlib`, `PyYAML`. No OS-specific tools; the OSM tags are read with the standard library.
Leaflet 1.9.4 is bundled in `viewer_template/vendor/` (BSD-2, licence included).

## What it does

| # | Module | Output |
|---|---|---|
| 1 | `load.py` | `edge_id = {osm_id}_{u}_{v}_{key}`; `in_report_area` (edge midpoint inside SPS_METRO); `zone` (municipality) |
| 2 | `enrich_tags.py` | Tags BASELINE_V2 did not keep, joined by `osm_id` from the clipped `.osm`: maxspeed, surface, lanes, access, highway, junction; gates (`barrier=gate`, `lift_gate`, `swing_gate`, `sliding_gate`, `entrance`; not kerbs or bollards) → `restricted_access` flag. One streaming pass, flat memory (~0.5 s and ~27 MB on a metro-size test file). `way_tags_*.csv` |
| 3 | `streets.py`, `gaps.py` | `streets_*.csv` (edges grouped by `ref`, else `name`; length-weighted betweenness); `ways_*.csv` (one row per OSM way: segments, length, **central_share** = share of its length in the top 1% edges); `bridges_*.csv` (bridges by rank); `gaps_*.csv` (missing name/ref/maxspeed/surface/lanes by zone and class, restricted-access share, dead-end share, intersections per km²) |
| 3b | `intersections.py` | `intersections_*.csv` + GPKG layer `intersections`: each junction with **legs** (edges), **n_streets** (distinct streets: `ref`, else `name`, else way id for unnamed), class (dead end, continuation, name change, 2 / 3 / 4 / 5+ streets), node betweenness and **hotspot** (3+ streets and top 10% betweenness). Junction nodes within `merge_radius_m` (15 m) that share a street are merged first (dual carriageways, roundabouts). `intersections_by_zone_*.csv` and the graph `graph_intersections` summarise by municipality. |
| 4 | `graphs.py` | top corridors (lollipop), betweenness histogram (log), share by class, gaps by zone; PNG + SVG + the CSV behind each |
| 5 | `poster.py` | `poster_*.png/pdf`: streets by betweenness class, buffer greyed, **names of the top corridors** (`label_top_n`), lollipop + histogram, credits, signature |
| 6 | `viewer.py` | `viewer/`: zoom-loaded web map (see below) |
| 7 | `export.py` | `network_*.gpkg` (edges, nodes, report and analysis boundaries) + CSVs |
| — | `palette.py` | `classes.colors` as a hex list, `custom:name` (from `palettes_custom.yaml`, shared with SDG11-TANAKA-STYLE) or `crameri:name` (optional `cmcrameri`), resampled to `classes.n`; lightness order, span and background contrast checked; origin recorded in provenance |
| — | `prov.py` | `provenance_*.json`: script version, config hash, input hashes, packages, stats, warnings, runtime |

All CSVs are UTF-8 with BOM (`utf-8-sig`). Names are never normalized (Ñ stays Ñ).

## Themes: cream and dark

`themes:` in the config defines each look (base `theme: light|dark`, its own palette and widths,
optional `background`, `ink`, `muted`, `buffer`, `accent`, `glow`).
- `poster.variants: [cream, dark]` → `poster_SPS_METRO_cream.png/pdf` and `poster_SPS_METRO_dark.png/pdf`.
  The dark poster adds a soft glow under the top classes (`glow_from_class`).
- `viewer.themes: [cream, dark]` → a **Mode** switch in the panel; the viewer starts in `themes.default`.

- Each palette is checked against its own background: on cream, lightness must fall from lowest to
  highest class; on dark, it must rise, so the main corridors always stand out.

## Checking a poster (standalone)

```bash
python scripts/present/check_poster.py output/present_SPS_METRO/poster_SPS_METRO_graphite.png
python scripts/present/check_poster.py "output/present_SPS_METRO/poster_*.png"      # all of them
```
Writes `poster_checks/<name>_check.png` (normal, deuteranopia, protanopia, tritanopia, greyscale),
`<name>_phone.png` (390 px wide; open at 100 %) and `<name>_check.json` (provenance).
Colour-vision model: Machado et al. 2009, severity 100, via `colorspacious` (`pip install colorspacious`).
Independent of the Tanaka project.

## Poster extent and labels (1.13.2)

- `poster.extent`: `report` (default), `analysis`, or a box `[lon_min, lat_min, lon_max, lat_max]`
  to frame the urban area when the municipality is much larger (Distrito Central).
- `poster.report_name`: text after the count of reported edges (default "inside the boundary").
- `poster.buffer_label`: legend text for the grey edges; default "buffer (computed, not reported)",
  or "crossing the limit (computed, not reported)" when there is no buffer.

## Poster line style and chart colours (1.14.0)

- `poster.style: lines` (default) draws the city posters like the circle posters: crisp lines,
  no halo, lower classes blended toward the background (`poster.fade`, 0.55 = lowest class 55 %
  background), widths from the theme times `poster.line_scale`. `style: glow` brings back the old
  halos on dark themes (`glow_from_class`).
- `poster.inset.line_scale` (default 1.0; 0.8 in both configs) replaces the fixed x1.6 that made the
  inset a knot of thick lines.
- `poster.legend_scale` (1.4) makes the legend text and swatches readable.
- Charts follow the map palette of each poster variant: lollipop dots and road-class bars in the
  highest class colour, the histogram coloured bar by bar by class (it doubles as the legend), the
  gaps and intersections bars from the upper part of the palette. Charts use the palette as
  configured (not faded) so the low classes stay readable. Stand-alone `graph_*` files use the
  default theme.
- Optional `classes.quantiles` (n - 1 rising cut points) instead of equal sixths, e.g.
  `[0.5, 0.75, 0.9, 0.97, 0.995]` keeps the top class to the busiest 0.5 % of edges. It changes the
  classes in the poster, viewer and exports alike, so it is left commented out for the published v1.0.
- SPS now uses the Tegucigalpa settings: thin widths on the dark themes and `backbone` as the default.

## Bridge map (1.16.0, optional)

`scripts/present/bridges.py`, run by `present.py` when the config has a `bridges:` block with
`make: true` (example in `config/new_blocks_bridges.yaml`; `--skip bridges` leaves it out).

- **What it shows:** every street faint (orientation only), the rivers, and every bridge on top in the
  palette's top colour: a line sized by how many of the shortest routes would cross it, plus a dot (bridges
  are tens of metres long, so on a whole-city map the line alone is a tick). The top `top_n` are numbered
  and named in a "Top bridges" chart; a summary gives the number of bridges and the share of route use on
  bridges carried by the top ones.
- **One bridge = OSM pieces tagged `bridge=yes`, inside the report area, that touch (within `merge_m`)
  and share a name or ref** (or both have none). Unnamed bridges are labelled "Unnamed bridge", numbered
  when repeated (with the zone where there are several zones, as in the SPS metro).
- **Same frame as the city poster:** round map, extent, centre and radius, places, legend position,
  themes (`poster.variants` unless `bridges.variants`), footer and signature.
- **Water:** local files only (`bridges.water`: path, layer, `where`, `kind` line/area); each needs an
  `origin` (name, url), recorded in provenance with the file hash. HydroRIVERS (as in SDG13-HND-FLOOD)
  or OSM water from the same .pbf both work.
- **Outputs:** `bridges_map_<ID>_<variant>.png/pdf`; `bridge_groups_<ID>.csv` (utf-8-sig): one row per
  physical bridge with rank, label, OSM ids, length, length-weighted and max betweenness, zone, lon/lat.
  `bridges_<ID>.csv` (every bridge piece) is unchanged.
- **What each bridge crosses** (`crosses` in `bridge_groups_<ID>.csv`): `water` = within `water_tol_m`
  (150 m; HydroRIVERS lines come from ~500 m cells, so the tolerance is generous) of a water feature;
  `road` = a street that is not a bridge crosses under it (an overpass); `other` = neither (a ravine, or a
  canal or creek missing from the water data). On the map: filled dot = over water, ring = over a road,
  smaller soft dot = other; the numbered circles use the same code (filled, ring, soft ring). The summary
  counts each kind. Without a water layer nothing can be "over water" (a WARNING says so).
- Rivers are drawn wider for larger rivers (`water_size_field`, HydroRIVERS `UPLAND_SKM`, log scale).
- `bridges.credits_extra` is added to `credits:` in the bridge map footer (e.g. the HydroRIVERS credit).
- Footer (all posters): the credits wrap before the signature and the stats line moves up to make room.
- Shares code with the poster: `poster.variant_cfg` (themes), `poster.footer` (stats, credits,
  signature, logo), the round frame and the numbering.

## Numbers in steps, never under a place name (1.15.8)

Each corridor number tries, in order: (1) a free spot along its street; (2) the same spots with the
circles allowed to touch each other (never a place name); (3) a free spot beside the street, with a thin
leader line back to it; (4) a forced spot that is still not under a place name; (5) only then anywhere.
A street lying entirely under a place name (e.g. in the historic centre) gets its number beside the name,
with a leader line.

## How to read it (1.15.6)

`poster.how_to_read`: one line under the subtitle telling readers what the map shows: "This map
highlights each street by how many of the shortest routes across the city would pass along it. The
strongest lines are the corridors. Routes are measured by distance, not travel time or traffic."
"Would" because betweenness counts potential routes, not measured traffic; the graph is weighted by
length. Worded to fit every theme (darkest on cream, brightest on dark); `false` removes it.
`how_to_read_y` (-0.12, 1.15.7) sets its height: just under the subtitle, clear of the map.

## Numbers never stacked (1.15.5)

The overlap test now measures each number's whole circle plus its buffer (it measured only the digits,
so circles could overlap), tries up to 40 pieces of the street at 5 points each, and only as a last resort
places the number at the free-est spot inside the map (farthest from the labels already placed).

## Corridors off the map (1.15.4)

With a round map, a top corridor can lie outside the circle (e.g. Cuyamel–San Cristóbal, far west of
the SPS metro). It gets no number on the map (a WARNING per poster says so), and the Top corridors chart
marks it "(off map)", so the chart and the map always agree.

## Number markers in the palette, with a buffer (1.15.3)

The corridor numbers are drawn in the palette's top class colour (number and ring), with a ring of
background colour around each circle (`label_number_halo`, points; 0 = none) so they stand out on busy
streets. `label_number_scale` sets their size.

## Every corridor numbered, logo on dark themes (1.15.2)

- With `label_style: numbers`, a chart street whose every spot collides gets its number at the first spot
  inside the map anyway, so each street in "Top corridors" has its number; a street with no piece inside
  the map is reported as a WARNING.
- Dark themes: `signature.logo_dark` if set; otherwise a mono logo with transparency is drawn in the ink
  colour, so it shows on the dark background.

## Round map fitted to the streets (1.15.1)

- `map_center: streets` (default) centres the circle on the middle (median) of the reported streets, so a
  city that spreads to one side of its historic centre leaves no empty band; `places` keeps the city centre.
- Without `map_radius_km` the radius fits the streets: `map_fit_quantile` (0.98) of their distances to the
  centre, plus 3 %.
- `show_boundary: false` hides the boundary outline; `legend_loc` / `legend_anchor` move the legend.
- A corridor now tries its 8 longest pieces at 3 points each before its number is skipped.

## Round map and numbered corridors (1.15.0)

- `poster.map_shape: round` clips the whole map to a circle, as in the city circle posters. Centre:
  `map_center` = `places` (first entry of `places.items`, the city centre; default), `extent`, or
  [lon, lat]; radius `map_radius_km`, else half the shorter side of the frame. Tegucigalpa uses it with
  the inset turned off.
- Labels are placed after the frame is set, places first, then corridors; a label that would overlap one
  already placed (measured on the rendered text) or fall outside the circle is skipped, and a corridor
  tries its three longest pieces before giving up.
- `poster.label_style: numbers` writes the corridor's rank in a small circle instead of its name; the
  "Top corridors" chart shows the same rank next to each name, so the chart is the key. `label_list_pos`
  adds a separate list beside the map instead. `label_style: names` keeps names on the map.

## Boundaries: HDX release of 8 Dec 2026 (config only)

The zones and the viewer's municipality outlines now read the whole-Honduras OCHA COD-AB file of the HDX
release of 8 Dec 2026 (`data/HND/hnd_admin2.shp`, fields `adm2_pcode` / `adm2_name`, P-codes
`HND.ddd.ddd`, e.g. Distrito Central `HND.008.001`, formerly `HN0801`). Its geometry was checked identical
to version 2016-10-05 on 9 Dec 2026 (0.00 km² difference for the SPS municipalities), so the report and
analysis polygons made from the 2016 file are kept as published and nothing is recomputed. Outputs carry
the zone **name**, not the code, so they do not change. Tegucigalpa's viewer now also outlines the
neighbouring municipalities within `context.clip_km`.

## Zoom to the streets (1.14.3)

`poster.extent: network` zooms the map to the streets reported inside the boundary, instead of the whole
boundary (`report`). Useful where the municipality is much bigger than the city, as in the Distrito
Central. `network_trim` (e.g. 0.005) ignores that share of the outermost streets on each side, if a few
long rural roads stretch the frame. Tegucigalpa uses `network`; SPS keeps `report`.

## Round inset and histogram spike (1.14.2)

- `poster.inset.shape: round` (default) draws the zoom as a circle inside `inset.bbox`, like the city
  circles; `radius_km` sets the radius; `shape: box` keeps the old rectangle. Lines are clipped to the
  circle, and the same circle is outlined on the main map.
- `poster.spike_note` / `graphs.spike_note`: a histogram bin far taller than the rest (more than 5x the
  median bin) gets a note; `{n}` = edges in it. With sampled betweenness every dead end receives the
  same minimum value (only trips to or from its tip use it), so the spike is the network's dead ends.
  Check before naming them in the note; `false` turns the note off.

## Viewer start (1.14.1)

The viewer opens centred on the city centre, at the same zoom as before (the one that shows the
whole area). The centre is `viewer.start.center` [lon, lat] if set, else the first entry of
`places.items`; `viewer.start.zoom` is optional. A button under the zoom control (⤢) goes back to
the whole area. The centre used goes into the provenance (`viewer_start`).

## Viewer

One site, one data folder per city, and a **City** selector when the site holds more than one.

```
viewer/
├── index.html  app.js  style.css  vendor/ (Leaflet)  logo.png
└── data/
    ├── cities.json            list of cities (id, name); written and updated by each run
    ├── SPS_METRO/             one folder per area.id
    │   ├── meta.json          title, classes, colours, citation, grid cells
    │   ├── overview.geojson   always loaded: top 10% edges + main road classes
    │   ├── background.geojson always loaded: every other street, simplified, faint, not clickable
    │   ├── context.geojson    optional outlines (e.g. Honduras adm02) with names on hover
    │   ├── intersections.geojson  loaded when switched on
    │   ├── top.geojson        top 100 edges (toggle)
    │   ├── boundaries.geojson report boundary (+ buffer, when there is one)
    │   └── chunks/*.geojson   2 km cells, loaded from zoom 14 for the visible area
    └── TGU/
```

- **One city or several.** Without `viewer.site_dir`, the run writes `<output>/viewer/` with this
  city only (what goes into that city's Zenodo record). With the same `viewer.site_dir` in several
  configs (e.g. `site_dir: site`), each run adds or replaces its own city in one shared site; the
  other cities are left alone. The selector is hidden when there is one city.
- **From the command line**, without touching the configs: `--site site` adds the city to `site/`
  (the per-city `<output>/viewer/` is not written in that run).
- **City options** (`viewer:`): `city_name` (in the selector; default `area.title`),
  `boundary_label` (default "Metro boundary"), `buffer_label` (default "Buffer"). When the report
  and analysis boundaries are the same (Tegucigalpa), the buffer toggle is hidden and grey means
  streets that cross the limit.
- **Links.** The address keeps the city and, once picked, the mode: `#city=TGU&mode=cream`.
  Switching city keeps a mode the person picked; otherwise each city opens in its own
  `themes.default`. An unknown city in the address falls back to the first one.
- **Needs a web server**: GitHub Pages, or locally `cd viewer && python -m http.server`, then
  open `http://localhost:8000`. Opening `index.html` by double-click will not load the data.
- **Basemap**: `viewer.basemap: none` (default) draws the streets on a plain cream or night
  background, with no key and no third party. `osm` uses OpenStreetMap tiles (light use, with
  attribution); a custom `{url, attribution, dark_url}` also works. CARTO tiles now need an API key.
- **Security**: Content-Security-Policy allows scripts only from the page itself, data only
  from `./data`, images only from the chosen basemap host (none by default); all OSM text is inserted as text, never HTML.
- **Mobile**: the panel becomes a bottom sheet under 640 px and starts collapsed.
- **Centrality slider**: *Show streets from class k up* hides the lower classes (class 1 = all
  streets; class 6 = only the top class, about the top 17%). The faint background stays for context.
- **Intersections** (menu): off / 3+ streets / 5+ streets / hotspots / all junctions. Circles grow
  with the number of streets meeting; hotspots have a ring. Loaded only when switched on.
- **Place names** (`places.items` in the config: name, lon, lat) are drawn on the poster and as
  labels in the viewer (toggle *Place names*). Record where the coordinates came from in `places.source`.
- **Main street names** (top `street_labels.top_n` corridors) appear as labels from zoom
  `street_labels.min_zoom`; toggle *Names* in the panel.
- **Street names** show on hover (from `name`, else `ref`); the popup has the full details.
- **How to cite** comes from `CITATION.cff` if present, otherwise from `cite:` in the config.

## Poster with several cities (circles)

`scripts/present/poster_cities.py --config config/poster_cities.yaml` puts each city's network in a
circle, side by side, with the city name letter-spaced, the country and the centre coordinates
underneath (in the style of John Nelson's "places I've called home" maps).

- Each city is read through **its own present config**: same files, same classes, nothing recomputed.
  Classes are computed **within each city**, so the poster compares cities by class, not by value.
- `same_scale: true` (default) draws every circle at the same scale, so size and shape compare honestly.
- Per city: `config`, `name`, `country`, `center` [lon, lat] (default: centroid of the report area),
  `radius_km`, `color_light` / `color_dark`, optional `note`.
- `themes: [light, dark]` writes one poster per theme; `--theme dark` for one only.
- Provenance: `provenance_poster_cities_<theme>.json` with each city's config hash, input file hashes,
  OSM snapshot and circle centre.
- No water or terrain layer yet (streets only).

## Checked

v1.13.0 (city switch): two cities in one site (one with a buffer, one without), switch, mode kept
across cities, address with an unknown city, phone view; no console errors. Synthetic data.

Tested end to end on a synthetic network (3,120 edges; desktop and phone screenshots, chunk
loading on zoom). **Not yet run on the real SPS data.** Fill in `TO CHECK` items in the config
(zone field names, boundaries source) before the first real run.

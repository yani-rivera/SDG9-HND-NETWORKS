# Stage 0 — OSM road network baseline (San Pedro Sula metro)

Part of **sdg9-accesibility**. This stage turns an OpenStreetMap snapshot into a road network
with node and edge centrality. Every later stage (weights → preprocess → netcore → compare)
reads its output.

---

## 1. Why the metro, not one city

San Pedro Sula, Choloma, La Lima, Villanueva and Chamelecón work as **one urban system**: people and goods
cross between them every day. No street network there can be understood inside a single
municipal boundary.

The method therefore uses three layers:

| Layer | What | Role |
|---|---|---|
| 1 | **SPS_METRO_BUF**: the metro plus a 5 km buffer | The run that counts. Centrality is computed on the whole system. |
| 2 | Metro results **split by municipality** (San Pedro Sula, Choloma, La Lima, Villanueva) | What is published per area. Only edges inside SPS_METRO are reported. |
| 3 | **Zone-alone runs** | Comparison only: how much each area depends on the others. |

The **buffer** exists because the metro also connects outward (toward Villanueva, Puerto Cortés,
El Progreso). Clipping exactly at the boundary would cut those links and understate the
centrality of the outer streets (the *edge effect*). The buffer area is computed but not reported.

> Status: layer 1 is in progress. Layers 2 and 3 are pending (layer 2 needs `edge_id`; see §7).

---

## 2. Folder layout

```
sdg9-accesibility/
├── OSM/osmnode/
│   └── honduras-260619.osm.pbf        # source snapshot (do not edit)
├── data/SPS/
│   ├── hnd_adm02_SPS.gpkg             # municipal boundaries (input to 4.0)
│   ├── SPS_METRO.geojson              # metro boundary (reporting area)
│   ├── SPS_METRO_BUF.geojson          # metro + 5 km (analysis area)
│   ├── SOURCE.txt                     # provenance notes for this stage
│   ├── osm/                           # clipped OSM files (generated)
│   └── network/SPS_METRO_BUF/         # BASELINE_V2 outputs (generated)
└── scripts/
    └── SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2.py
```

---

## 3. Inputs and provenance

| Input | Value |
|---|---|
| OSM source | Geofabrik, `honduras-260619.osm.pbf` (snapshot **2026-06-19**) |
| OSM licence | © OpenStreetMap contributors, ODbL 1.0 |
| Metro boundary | `SPS_METRO.geojson`: San Pedro Sula (HN0501) + Choloma (HN0502) + La Lima (HN0512) + Villanueva (HN0511), whole municipalities from OCHA COD-AB adm2 (`SPS_METRO.gpkg`, layer `pasted_features`, 4 features), dissolved. EPSG:4326, 1 feature, MultiPolygon. Extent ≈ 88.41°W–87.77°W, 15.21°N–15.76°N (≈ 69 × 61 km). Chamelecón lies inside the SPS municipality. |
| Boundary source | OCHA COD-AB Honduras, administrative level 2 (fields `admin2Pcod`, `admin2Name`); *TO FILL IN: version date (`date`/`validOn`) and licence* |
| Buffer | `SPS_METRO` reprojected to EPSG:32616, buffered 5000 m (dissolved), saved back to EPSG:4326 |

**Note:** the boundary is **administrative**, not the built-up area. It includes the Merendón
mountains and rural Choloma. Only roads enter the graph, so this adds few edges, but readers
should know the "metro" is a municipal union.

**Snapshot rule:** Tegucigalpa (`tgu_clipped.osm.pbf`) comes from the same 2026-06-19 file, so
TGU and SPS are directly comparable. If the source is ever refreshed, rerun **all** cities.

---

## 4. Steps

> **Where to stand:** run every terminal command from the **project root**,
> `sdg9-accesibility/`. All paths in this document are relative to it
> (`OSM/osmnode/...`, `data/SPS/...`, `scripts/...`).
>
> ```bash
> cd /Users/yani_1/Documents/sdg9-accesibility
> pwd        # should end in /sdg9-accesibility
> ls         # should show: OSM  data  scripts  (and docs)
> ```
>
> If osmium says `Open failed ... No such file or directory`, you are almost certainly
> in the wrong folder (for example inside `OSM/osmnode/`).
>
> Step 4.0 is done in QGIS, so it has no terminal location; just save the files where it says.

### 4.0 Build the area polygons (QGIS)

The clip needs two polygons: the **metro** (reporting area) and the **metro + buffer**
(analysis area). Both are made from the municipal boundaries in `hnd_adm02_SPS.gpkg`.

**a. Metro polygon: select, dissolve, export**

1. Load `hnd_adm02_SPS.gpkg`.
2. Select the three municipalities (**Select by Expression**):
   ```
   "admin2Pcod" IN ('HN0501', 'HN0502', 'HN0512', 'HN0511')
   ```
   San Pedro Sula, Choloma, La Lima, Villanueva. Chamelecón is inside the SPS municipality.
   Puerto Cortés is **not** included in this version.
3. **Vector → Geoprocessing → Dissolve** (selected features only) → one feature.
4. Export as **GeoJSON, EPSG:4326** → `data/SPS/SPS_METRO.geojson`.
5. Check (Layer Properties → Information): EPSG:4326, **feature count 1**.

**b. Buffer: reproject, buffer, export**

A buffer in metres needs a metric CRS, so the metro is reprojected first:

1. **Vector → Data Management Tools → Reproject Layer**: `SPS_METRO` → **EPSG:32616**
   (UTM 16N).
2. **Vector → Geoprocessing → Buffer**: distance **5000** (m), tick **Dissolve result**.
3. Export the result as **GeoJSON, EPSG:4326** → `data/SPS/SPS_METRO_BUF.geojson`
   (osmium only reads lon/lat).

Record in `SOURCE.txt`: the boundary layer, the selection expression, and the buffer distance.

### 4.1 Clip, keep roads, convert

From the project root:

```bash
P=OSM/osmnode/honduras-260619.osm.pbf
B=data/SPS
mkdir -p "$B/osm"

osmium extract -p "$B/SPS_METRO_BUF.geojson" "$P" -o "$B/osm/SPS_METRO_BUF.osm.pbf" --overwrite
osmium tags-filter "$B/osm/SPS_METRO_BUF.osm.pbf" w/highway -o "$B/osm/SPS_METRO_BUF_roads.osm.pbf" --overwrite
osmium cat "$B/osm/SPS_METRO_BUF_roads.osm.pbf" -o "$B/osm/SPS_METRO_BUF.osm" --overwrite
```

| Command | Does |
|---|---|
| `extract -p` | Cuts Honduras to the buffered metro polygon (default strategy `complete_ways`: ways crossing the edge are kept whole). |
| `tags-filter w/highway` | Keeps only ways tagged `highway`, plus the nodes they reference. |
| `cat` | Converts PBF to OSM XML, which BASELINE_V2 reads. |

Check:
```bash
osmium fileinfo -e "$B/osm/SPS_METRO_BUF_roads.osm.pbf" | grep -E "Number of|Bounding"
```
The bounding box should be close to the buffered extent.

Tested with osmium 1.19.1 / libosmium 2.23.1.

### 4.2 Build the network and compute centrality

Same place: the project root. If this is a new terminal, set `B` again.

```bash
B=data/SPS

python scripts/SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2.py \
  --osm_xml "$B/osm/SPS_METRO_BUF.osm" \
  --output_dir "$B/network/SPS_METRO_BUF" \
  --label SPS_METRO_BUF \
  --city "San Pedro Sula metro (SPS, Choloma, La Lima, Villanueva) + 5 km buffer" \
  --country Honduras \
  --osm_snapshot_date 2026-06-19 \
  --source_format "Geofabrik honduras-260619.osm.pbf; osmium extract -p SPS_METRO_BUF.geojson; tags-filter w/highway; osmium cat to .osm" \
  --edge_betweenness_sample 2000 \
  --node_betweenness_sample 2000 \
  --seed 42 \
  --calculate_pagerank false \
  --calculate_eigenvector false \
  --top_n 100
```

---

## 5. Parameters and why

| Parameter | Value | Reason |
|---|---|---|
| Graph | Undirected, weighted by length | **Structural** centrality: how the street layout channels shortest paths. Not driving behaviour; one-way rules are ignored. |
| Road classes | **All `highway=*`** (vehicle roads, service roads, tracks, paths, footways) | Decision for this release: the full set of ways people can move along. Later stages (accessibility, corridors) may filter to vehicle-only; that filter will be documented there. **Must match across cities.** *TO CHECK: Tegus used the same `w/highway` filter.* |
| Component | Largest connected component | Isolated fragments have no meaningful betweenness. |
| Betweenness | Sampled, k = 2000, seed 42 | Exact betweenness on a metro-size graph can take hours. k = 2000 ranks main corridors reliably and is reproducible with the seed. **Use the same k for every city.** *TO CHECK: what k Tegus used.* |
| PageRank / eigenvector | Off | Faster first run; eigenvector may not converge on large graphs. |
| Top N | 100 | Size of the `top_nodes` / `top_edges` lists. |

---

## 6. Outputs (`data/SPS/network/SPS_METRO_BUF/`)

| File | Content |
|---|---|
| `osm_edges_SPS_METRO_BUF.csv` / `.gpkg` | Edges (LCC): `u, v, key, osm_id, name, ref, fclass, bridge, tunnel, layer, oneway, length_m, edge_betweenness_centrality, edge_betweenness_rank, pipeline_version, processed_at` |
| `osm_nodes_SPS_METRO_BUF.csv` / `.gpkg` | Nodes (LCC) with degree, closeness and node betweenness |
| `top100_edges_SPS_METRO_BUF.csv` / `top100_nodes_SPS_METRO_BUF.csv` | Top 100 by betweenness |
| `network_summary_SPS_METRO_BUF.csv` | Counts: nodes, edges, components, largest-component share |
| `network_metadata_SPS_METRO_BUF.json` | Run parameters, input path, snapshot date, script version |
| `processing_log_SPS_METRO_BUF.txt` | Run log (written at the end of the run) |

Notes on the columns:
- `edge_betweenness_centrality` is **normalized** (values are small, e.g. 1e-6); use the rank or a log scale to compare.
- No `edge_id` column: an edge is identified by `osm_id` + `u` + `v` + `key`. The presentation stage builds `edge_id = {osm_id}_{u}_{v}_{key}` from these, so no rerun is needed.
- No `surface`, `lanes` or `maxspeed` columns, so attribute-gap statistics are limited to `name` and `ref`.
- `pipeline_version` holds the script name without its version number; the version is in the metadata JSON.
- `processed_at` has no time zone (local time, UTC−6).

### First run (SPS_METRO_BUF, 2026-12-07)

| Item | Value |
|---|---|
| Highway ways | 30,529 (all kept) |
| Road nodes referenced | 170,617 (0 missing) |
| Graph nodes / edges | 56,023 / 77,314 |
| Connected components | 96 |
| Largest component | 55,365 nodes (98.8%), 76,708 edges; next largest 113 nodes |

**Runtime** (MacBook Pro, Apple silicon, Python 3 / networkx):

| Step | Time |
|---|---|
| Passes 1–3 (scan, build graph) | ~1 s |
| Node metrics: degree + **closeness (exact)** + node betweenness (k = 2000) | 4,134 s (~69 min) |
| Edge betweenness (k = 2000) | 392 s (~6.5 min) |

Closeness dominates: it runs exact (all 55,365 sources) and has no sampling option, while
each sampled betweenness takes ~6–7 min. Sampled betweenness scales roughly linearly with k
(Brandes, O(k·(m + n log n))).

Top highway classes: residential 18,319 · service 6,808 · unclassified 1,369 · track 1,072 ·
tertiary 698 · path 580 · footway 399 · secondary 271 · trunk 215 · trunk_link 209 ·
living_street 187 · primary 186 · primary_link 81 · secondary_link 50 · tertiary_link 34.

---

## 7. Known limitations (from code review, pending fixes)

| # | Issue | Effect | Priority |
|---|---|---|---|
| A | **No `edge_id`** in the output | Handled for this release: the presentation stage builds `{osm_id}_{u}_{v}_{key}`. Still worth adding in BASELINE_V2 itself later. | Medium |
| B | **Source not recorded in metadata** | `network_metadata.json` names the `.osm`, not the `.pbf`, its URL, the clip polygon or the osmium commands. Kept in `--source_format` and `SOURCE.txt` until fixed. | High |
| C | `oneway` reads only yes/true/1 | `-1` and implicit one-ways (roundabouts, motorways) are missed. **No effect on centrality** (undirected graph); affects netcore. | Medium |
| D | Undirected, length-weighted graph | Must be stated in every release (§5). | Doc |
| E | Largest component only; segments crossing the clip edge dropped | Both counted in the summary; report them in release notes. | Doc |
| G | **Gated communities not taken into account** (same as Tegucigalpa) | Access restrictions (`access=private`, `barrier=gate`) are ignored, so streets inside gated colonias are treated as open. Shortest paths may cut through areas residents and the public cannot cross, slightly lowering the centrality of the public streets around them. Consistent across cities; a possible v2 flag. | Doc |
| F | `maxspeed` not kept | netcore's speed model could use it. | Low |

---

## 8. Citation and licence

- Road data © OpenStreetMap contributors, available under the ODbL 1.0. Derived network
  layers that contain OSM attributes remain under ODbL.
- Code: *TO FILL IN: repo licence and CITATION.cff*
- Author: Yanira A Rivera (ORCID 0000-0003-3309-5256)

---

## 9. Next

1. Finish layer 1 and fill in the *TO CHECK* items from the real run.
2. UPDATE BASELINE_V2: `edge_id` (A) and source provenance (B).
3. Zone split (layer 2) and zone-alone runs (layer 3).
4. Fold this file into the project's `TECHNICAL.md`.

**v2 (after this release):** colonia boundaries for San Pedro Sula (from an old municipal
DXF: CRS, polygonize, names to check), Chamelecón built from its colonias, zone-alone runs and
the dependency comparison, and possibly a gated-community flag.

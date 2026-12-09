# SDG9-HND-NETWORKS

**Many Paths, One Country** <!-- TO CHOOSE: series title -->: the street networks of Honduran cities,
city by city, from OpenStreetMap. Structural centrality (edge betweenness, closeness), the streets
and intersections that carry it, data gaps, posters and an interactive viewer.

This is the first stage of a longer piece of work: later stages (corridors, accessibility) build on
these networks.

**Cities so far:** San Pedro Sula metro (San Pedro Sula, Choloma, La Lima, Villanueva) and
Tegucigalpa (Distrito Central).

- Interactive viewer: https://yani-rivera.github.io/SDG9-HND-NETWORKS/
- Data: Zenodo, one record per city (see [Data](#data))
- Code: this repository (MIT)

---

## What it does

```
OSM extract (.pbf) ──► stage 0: extract ──► BASELINE_V2 ──► present ──► posters, viewer, layers
 + municipalities        municipalities      graph +         streets, intersections, gaps,
   (OCHA COD-AB)         → polygon (+buffer)  centrality       graphs, GPKG + CSV, provenance
                         → osmium clip
```

| Stage | Script | Config | Docs |
|---|---|---|---|
| 0. Extract | `scripts/extract/extract_city.py` | `config/cities/<CITY>.yaml` | `docs/01_extract_city.md` |
| Network | `scripts/SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2.py` | called by stage 0 | `docs/00_network_baseline.md` |
| Present | `scripts/present/present.py` | `config/present_<CITY>.yaml` | `docs/10_presentation.md` |
| Poster, several cities | `scripts/present/poster_cities.py` | `config/poster_cities.yaml` | `docs/10_presentation.md` |

**Method in one paragraph.** All OpenStreetMap ways tagged `highway` are clipped to the city
(municipalities from the OCHA COD-AB), with ways that cross the limit kept whole. An undirected,
length-weighted graph is built from the real OSM topology; metrics are computed on its largest
connected component. Edge betweenness is sampled (k source nodes, fixed seed); closeness is exact.
Results are classified in quantile classes on a log scale **within each city**: compare cities by
class, not by value. Where cities are interlinked (San Pedro Sula metro), the graph is computed on
the metro plus a 5 km buffer so that links across the limit count; results are reported inside the
metro only (`in_report_area`). Tegucigalpa sits in a closed basin and is analysed alone, without a
buffer.

**What it is not.** Potential corridors from the street layout, not measured traffic. The graph
treats every street as open, including gated communities. OSM completeness varies by area; the
gaps tables say where.

---

## Quick start

Run everything from the project root.

```bash
pip install geopandas pyogrio shapely pyproj networkx matplotlib pyyaml numpy pandas colorspacious
pip install cmcrameri            # optional: Crameri palettes (crameri:...)
# osmium-tool for stage 0: conda install -c conda-forge osmium-tool  (or brew / apt)
```

Small end-to-end test (one municipality, La Lima; outputs only under `data/TEST/`):

```bash
python scripts/extract/extract_city.py --config config/cities/TEST_LALIMA.yaml --dry_run
python scripts/extract/extract_city.py --config config/cities/TEST_LALIMA.yaml
```

Present a city (from a finished network):

```bash
python scripts/present/present.py --config config/present_SPS_METRO.yaml
python scripts/present/present.py --config config/present_TGU.yaml --skip enrich
```

One viewer with a city switch, then open `http://localhost:8000`:

```bash
python scripts/present/present.py --config config/present_SPS_METRO.yaml --skip enrich graphs poster export --site site
python scripts/present/present.py --config config/present_TGU.yaml --skip enrich graphs poster export --site site
cd site && python -m http.server
```

Poster with both cities in circles:

```bash
python scripts/present/poster_cities.py --config config/poster_cities.yaml
```

Change the configs, not the code. Every run writes a provenance JSON (script version, config and
input hashes, package versions, warnings).

---

## Inputs (not in this repository)

| Input | Source | Version used | Put it in |
|---|---|---|---|
| OpenStreetMap, Honduras | Geofabrik, `honduras-260619.osm.pbf` — https://download.geofabrik.de/central-america/honduras.html | snapshot 2026-06-19 (`osmosis_replication_timestamp=2026-06-19T20:21:41Z`) | `OSM/osmnode/` |
| Municipalities (adm2) | OCHA COD-AB Honduras (SINIT/SEPLAN), HDX — https://data.humdata.org/dataset/cod-ab-hnd | HDX release 8 Dec 2026, `hnd_admin2.shp` (P-codes `HND.ddd.ddd`); geometry identical to version 2016-10-05 (`hnd_admbnda_adm2_sinit_20161005`, codes `HNdddd`), checked 9 Dec 2026. The report and analysis polygons were made from the 2016 file and kept. | `data/HND/` |
| Finished networks | Zenodo records below | v1 | `data/<CITY>/network/` |

Licence of the COD-AB: as stated on the HDX page (https://data.humdata.org/dataset/cod-ab-hnd). OSM data: ODbL 1.0, © OpenStreetMap contributors.

If an input is missing, the scripts stop and name the file and the folder it should be in.

## Data

| City | Record | Notes |
|---|---|---|
| San Pedro Sula metropolitan area | https://doi.org/10.5281/zenodo.24981270 | metropolitan area + 5 km buffer, k = 2000, seed 42 |
| Tegucigalpa (Distrito Central) | https://doi.org/10.5281/zenodo.20818187 | no buffer, k = 500. v1.0 stated a May 2025 snapshot; the data are of 2026-06-19 (corrected in v1.1). File names keep the label `TGU_2025_05`. |

Both cities come from the same OSM snapshot (2026-06-19).

---

## Repository layout

```
config/
  cities/            stage 0, one file per city (SPS_METRO, TGU, TEST_LALIMA)
  present_*.yaml     presentation, one file per city
  poster_cities.yaml several cities in circles
catalogs/            palette library (palettes_custom.yaml)
assets/              logo for the signature
scripts/
  extract/           stage 0
  present/           streets, intersections, gaps, graphs, posters, viewer, export
docs/                00 network, 01 extract, 10 presentation
site/                combined viewer (GitHub Pages); site/data is derived OSM data (ODbL)
data/ output/ OSM/   not in git: inputs and results (Zenodo)
```

## Conventions

- Config-driven and modular; no paths or parameters in the code.
- Platform-independent (macOS, Linux, Windows); no OS-specific dependencies.
- CSV written as UTF-8 with BOM (`utf-8-sig`) so spreadsheets open accents correctly.
- Names are never normalised: Ñ stays Ñ (CAÑADA is not CANADA).
- Every local input records where and when it was obtained.

## Viewer

Static site, no server code: Leaflet (vendored, no CDN), streets loaded in 2 km chunks as you zoom.
Content-Security-Policy limits scripts and data to the site itself; all OSM text is inserted as text,
never as HTML. Works on phones (the panel becomes a bottom sheet). No basemap by default (no API key,
no third party).

## Licences

- **Code:** MIT (`LICENSE`).
- **Data** (outputs and `site/data/`): derived from OpenStreetMap, **ODbL 1.0**, © OpenStreetMap contributors.
- **Docs, posters:** CC BY 4.0.
- Boundaries: OCHA COD-AB, licence as stated on HDX.

The circle layout of the multi-city poster is inspired by John Nelson's city maps.

## How to cite

See `CITATION.cff` (code). Cite the data through each city's Zenodo record.

## Author

Yanira A Rivera, independent researcher · ORCID [0000-0003-3309-5256](https://orcid.org/0000-0003-3309-5256)

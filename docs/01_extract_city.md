# Step 0 runner — `extract_city.py`

Automates Step 0 (see `00_network_baseline.md`) for any city, from one config.

```bash
python scripts/extract/extract_city.py --config config/cities/SPS_METRO.yaml --dry_run   # show commands
python scripts/extract/extract_city.py --config config/cities/SPS_METRO.yaml             # run all
python scripts/extract/extract_city.py --config config/cities/SPS_METRO.yaml --only osm  # one step
```
Run from the project root. Steps:

0. **select** — from the **whole-Honduras OCHA COD-AB adm2** layer, keep the municipalities listed in
   `polygons.select.keep` (by `admin2Pcod`), save them (`*_municipalities.gpkg`) and their dissolved
   outline (the report polygon). The choice of municipalities is the author's and is stated in
   `select.note`; it is recorded in the provenance with the adm2 file's hash, source and download date.
1. **buffer** — analysis polygon = report polygon + `buffer_m` (in `metric_crs`), saved in EPSG:4326.
   An existing analysis polygon is **kept** unless `--force` (so a published input is not changed by accident).
2. **osm** — `osmium extract -p` (strategy `complete_ways`), `tags-filter w/highway`, `cat` to OSM XML.
3. **baseline** — BASELINE_V2 with `k`, `seed`, PageRank/eigenvector switches from the config
   (same values for every city). This is the long step (~75 min for the SPS metro; closeness is exact).

**Switching steps on and off.** `steps:` in the config turns each step on (`true`, default) or off
(`false`). A step that is off is skipped and logged as such; the provenance still records the hashes
of the existing files it would have produced. The SPS config has every step off, because the
published run (2026-12-07) was done by hand: running it only documents the inputs and outputs.
`--only <step>` runs a single step (if it is switched on).

**Testing the whole chain safely.** `config/cities/TEST_LALIMA.yaml` runs every step on La Lima
+ 1 km and writes only to `data/TEST/` (inputs: the same Honduras `.pbf` and the whole-Honduras adm2;
outputs: polygons, OSM extract, network, provenance). It takes minutes, and nothing published is touched.

Writes `data/<city>/extract_provenance_<label>.json`: script version, config hash, SHA-256 of the
source `.pbf`, the polygons, the roads extract and the BASELINE_V2 script, the osmium version, every
command and its run time. `source.name`, `source.snapshot` and `source.obtained` are required.

Needs: Python with geopandas and PyYAML; **osmium-tool** on the PATH
(`conda install -c conda-forge osmium-tool`, available for macOS, Linux and Windows).

For Tegucigalpa: `keep: ["HN0801"]` (Distrito Central).

A new city = copy `config/cities/SPS_METRO.yaml`, change `city`, `city_name`, `polygons`, `output`.
Keep `osm.filter`, `baseline.k` and `baseline.seed` identical so cities stay comparable.

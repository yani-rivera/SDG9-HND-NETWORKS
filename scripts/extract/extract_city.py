"""Stage 0 for one city: municipalities -> polygon + buffer -> osmium clip -> roads -> OSM XML -> BASELINE_V2.

Run from the project root:
    python scripts/extract/extract_city.py --config config/cities/SPS_METRO.yaml --dry_run
    python scripts/extract/extract_city.py --config config/cities/SPS_METRO.yaml
    python scripts/extract/extract_city.py --config config/cities/SPS_METRO.yaml --only osm
Writes data/<city>/extract_provenance_<city>.json with hashes, commands and versions.

buffer_m: 0 (or missing) means "no buffer": the analysis polygon is written as an exact
copy of the report polygon, and the provenance says so.
"""
import argparse
import os
import shutil
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baseline   # noqa: E402
import boundary   # noqa: E402
import osm        # noqa: E402
from prov import Provenance  # noqa: E402

__version__ = "1.1"

REQUIRED = ["city", "source", "polygons", "osm", "baseline", "output"]


def load(path):
    with open(path, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    miss = [k for k in REQUIRED if k not in cfg]
    if miss:
        raise SystemExit(f"config: missing {miss}")
    sel = (cfg.get("polygons") or {}).get("select")
    if sel and (cfg.get("steps") or {}).get("select", True):
        for k in ("adm2", "code_field", "name_field", "keep", "note", "source_name", "obtained"):
            if not sel.get(k):
                raise SystemExit(f"config: polygons.select.{k} is required")
        if not os.path.exists(sel["adm2"]):
            raise SystemExit(f"polygons.select.adm2 not found: {sel['adm2']}")
    for k in ("report", "analysis"):
        if not (cfg.get("polygons") or {}).get(k):
            raise SystemExit(f"config: polygons.{k} is required")
    s = cfg["source"]
    for k in ("pbf", "name", "snapshot", "obtained"):
        if not s.get(k):
            raise SystemExit(f"config: source.{k} is required (where the .pbf came from, and when)")
    if not os.path.exists(s["pbf"]):
        raise SystemExit(f"source.pbf not found: {s['pbf']} (run from the project root)")
    if (cfg.get("steps") or {}).get("baseline", True) and not os.path.exists(cfg["baseline"]["script"]):
        raise SystemExit(f"baseline.script not found: {cfg['baseline']['script']}")
    return cfg


STEPS = ("select", "buffer", "osm", "baseline")


def enabled(cfg, step, only):
    """A step runs if it is switched on in config 'steps' (default on) and matches --only."""
    on = (cfg.get("steps") or {}).get(step, True)
    return bool(on) and (only is None or only == step)


def step_select(cfg, pol, a, prov):
    """0. municipalities from the whole-country adm2 layer -> report polygon."""
    sel = pol.get("select")
    if sel and not enabled(cfg, "select", a.only):
        prov.step("select", note="skipped (disabled in config or not selected)")
    if sel and enabled(cfg, "select", a.only):
        print("[0/3] select municipalities from adm2 and dissolve")
        prov.file("adm2_source", sel["adm2"])
        prov.rec["selection"] = {k: sel.get(k) for k in ("adm2", "layer", "code_field", "keep", "note",
                                                          "source_name", "source_url", "obtained")}
        exists = os.path.exists(pol["report"])
        if exists and not a.force:
            print(f"  {pol['report']} exists: kept as is (use --force to rebuild it)")
        elif not a.dry_run:
            members = boundary.select_municipalities(
                sel["adm2"], sel.get("layer"), sel["code_field"], sel["name_field"], sel["keep"],
                pol["report"], sel.get("members_out", os.path.splitext(pol["report"])[0] + "_municipalities.gpkg"))
            prov.rec["selection"]["members"] = members
            print("  " + ", ".join(f"{c} {n}" for c, n in members))
        prov.step("select", note="kept existing" if exists and not a.force else
                  f"{len(sel['keep'])} municipalities dissolved -> {pol['report']}")
    prov.file("report_polygon", pol["report"])


def step_buffer(cfg, pol, a, prov):
    """1. analysis polygon: report + buffer, or an exact copy of the report when buffer_m is 0."""
    if not enabled(cfg, "buffer", a.only):
        prov.step("buffer", note="skipped (disabled in config or not selected)")
        return
    print("[1/3] analysis polygon (report + buffer)")
    bm = pol.get("buffer_m") or 0
    crs = pol.get("metric_crs", "EPSG:32616")
    exists = os.path.exists(pol["analysis"])
    if exists and not a.force:
        note = f"kept existing {pol['analysis']}"
    elif bm > 0:
        if not a.dry_run:
            boundary.make_buffer(pol["report"], pol["analysis"], bm, crs, pol.get("report_layer"))
        note = f"{bm} m in {crs} -> {pol['analysis']}"
    else:
        if not a.dry_run:
            if not os.path.exists(pol["report"]):
                raise SystemExit(f"report polygon not found: {pol['report']} (run the select step first)")
            if os.path.abspath(pol["report"]) != os.path.abspath(pol["analysis"]):
                shutil.copyfile(pol["report"], pol["analysis"])
        note = f"no buffer (buffer_m = 0): copy of {pol['report']} -> {pol['analysis']}"
    print("  " + note)
    prov.step("buffer", note=note)


def step_osm(cfg, out, city, poly, a, prov):
    """2. osmium: clip the source .pbf to the analysis polygon, keep roads, write OSM XML."""
    xml = os.path.join(out["osm_dir"], f"{city}.osm")
    roads_existing = os.path.join(out["osm_dir"], f"{city}_roads.osm.pbf")
    if not enabled(cfg, "osm", a.only):
        prov.step("osm", note="skipped (disabled in config or not selected)")
        prov.file("roads_pbf", roads_existing)
        prov.file("osm_xml", xml)
        return xml
    print("[2/3] osmium: clip, roads, OSM XML")
    exe, ver = osm.osmium_version() if not a.dry_run else ("osmium", "dry run")
    prov.rec["osmium"] = ver
    o = cfg["osm"]
    prov.rec["osm_profile"] = o.get("profile", "all highway ways (no profile set)")
    _, roads, xml = osm.clip_roads(exe, cfg["source"]["pbf"], poly, out["osm_dir"], city,
                                   o.get("filter", ["w/highway"]), o.get("strategy", "complete_ways"),
                                   a.dry_run, prov)
    prov.file("roads_pbf", roads)
    return xml


def step_baseline(cfg, out, city, xml, a, prov):
    """3. BASELINE_V2: build the graph and the centrality measures."""
    if not enabled(cfg, "baseline", a.only):
        prov.step("baseline", note="skipped (disabled in config or not selected)")
        for name in (f"osm_edges_{city}.gpkg", f"osm_edges_{city}.csv", f"osm_nodes_{city}.gpkg",
                     f"network_metadata_{city}.json", f"network_summary_{city}.csv"):
            prov.file(f"network:{name}", os.path.join(out["network_dir"], name))
        return
    print("[3/3] BASELINE_V2 (long: closeness is exact)")
    prov.file("baseline_script", cfg["baseline"]["script"])
    prov.rec["baseline"] = cfg["baseline"]
    baseline.run(cfg, xml, out["network_dir"], a.dry_run, prov)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry_run", action="store_true", help="print the commands, run nothing")
    ap.add_argument("--only", choices=list(STEPS), help="run one step")
    ap.add_argument("--force", action="store_true",
                    help="rebuild the analysis polygon even if it exists (changes the published input)")
    a = ap.parse_args()
    cfg = load(a.config)
    city, out = cfg["city"], cfg["output"]
    os.makedirs(out["osm_dir"], exist_ok=True)
    os.makedirs(out["network_dir"], exist_ok=True)
    for k in ("report", "analysis"):
        d = os.path.dirname(cfg["polygons"][k])
        if d:
            os.makedirs(d, exist_ok=True)
    prov = Provenance(cfg, a.config)
    prov.rec["extract_city_version"] = __version__
    prov.file("source_pbf", cfg["source"]["pbf"])
    pol = cfg["polygons"]

    step_select(cfg, pol, a, prov)
    step_buffer(cfg, pol, a, prov)

    poly = pol["analysis"]
    if not a.dry_run and enabled(cfg, "osm", a.only):
        if not os.path.exists(poly):
            raise SystemExit(f"analysis polygon not found: {poly} (run the select and buffer steps first)")
        poly = boundary.single_feature_4326(poly, os.path.join(out["osm_dir"], f"{city}_polygon_4326.geojson"))
    prov.file("analysis_polygon", poly)

    xml = step_osm(cfg, out, city, poly, a, prov)
    step_baseline(cfg, out, city, xml, a, prov)

    if cfg.get("steps_note"):
        prov.rec["steps_note"] = cfg["steps_note"]
    p = prov.write(os.path.join(os.path.dirname(out["osm_dir"].rstrip("/")) or ".",
                                f"extract_provenance_{city}{'_dryrun' if a.dry_run else ''}.json"))
    print(f"done. provenance: {p}")


if __name__ == "__main__":
    main()

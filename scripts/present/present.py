"""Presentation stage for a BASELINE_V2 network: layers, gaps, graphs, poster, viewer.

Run from the project root:
    python scripts/present/present.py --config config/present_SPS_METRO.yaml
Everything that changes between cities lives in the config; the code is not edited.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config as C          # noqa: E402
import enrich_tags          # noqa: E402
import export               # noqa: E402
import gaps as G            # noqa: E402
import graphs               # noqa: E402
import intersections as X   # noqa: E402
import load                 # noqa: E402
import palette              # noqa: E402
import poster               # noqa: E402
import bridges                      # noqa: E402
import streets as S         # noqa: E402
import viewer               # noqa: E402
from prov import Provenance  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--skip", nargs="*", default=[],
                    choices=["enrich", "graphs", "poster", "bridges", "viewer", "export"],
                    help="steps to skip (for quick iterations)")
    ap.add_argument("--site", default=None,
                    help="shared viewer folder: add this city to it (city switch); default <output>/viewer")
    a = ap.parse_args()

    cfg = C.load_config(a.config)
    if a.site:
        cfg.setdefault("viewer", {})["site_dir"] = a.site
    out = cfg["output"]["dir"]
    os.makedirs(out, exist_ok=True)
    prov = Provenance(cfg, a.config)
    palette.resolve(cfg, prov)          # palette names -> hex, before anything is drawn
    crs = cfg["area"].get("metric_crs", "EPSG:32616")
    flag = (cfg.get("export") or {}).get("flag_column", "in_report_area")

    print("[1/7] load network")
    e = load.load_edges(cfg, prov)
    nodes = load.load_nodes(cfg, prov)
    report = load.flag_report_area(e, cfg, crs, prov)
    buffer = load.read_boundary(cfg["area"]["analysis_boundary"], crs)
    zones = load.assign_zones(e, cfg, crs, prov)

    if "enrich" not in a.skip:
        print("[2/7] enrich OSM tags")
        e = enrich_tags.enrich(e, cfg, out, prov)

    print("[3/7] streets and gaps")
    st = S.aggregate(e, cfg, flag)
    wy = S.aggregate_ways(e, cfg, flag)
    prov.stat("ways_with_central_length", int((wy["central_share"] > 0).sum()))
    gp = G.gaps(e, zones, cfg, flag, prov)
    xi = xz = None
    if (cfg.get("intersections") or {}).get("make", True):
        print("      intersections")
        xi = X.classify(e, nodes, zones, cfg, flag, crs, prov)
        xz = X.summary_by_zone(xi, flag)

    if "graphs" not in a.skip and C.section(cfg, "graphs") is not None:
        print("[4/7] graphs")
        graphs.make_all(e, st, gp, cfg, out, flag, prov, xz)
    if "poster" not in a.skip and C.section(cfg, "poster"):
        print("[5/7] poster")
        poster.make_variants(e, st, gp, report, buffer, cfg, out, flag, prov, crs)
    if "bridges" not in a.skip and (cfg.get("bridges") or {}).get("make"):
        print("      bridge map")                    # optional: only with a bridges: block, make: true
        bridges.make_variants(e, report, buffer, cfg, out, flag, prov, crs)
    if "viewer" not in a.skip and C.section(cfg, "viewer"):
        print("[6/7] viewer")
        viewer.make(e, report, buffer, cfg, out, flag, prov, crs, xi)
    if "export" not in a.skip:
        print("[7/7] export layers")
        export.write(e, nodes, st, gp, wy, xi, xz, report, buffer, cfg, out, prov, crs)

    p = prov.write(os.path.join(out, (cfg.get("provenance") or {}).get("output", "provenance.json")))
    print(f"done -> {out}  (provenance: {p})")


if __name__ == "__main__":
    main()

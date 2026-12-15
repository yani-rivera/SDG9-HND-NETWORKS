"""Run BASELINE_V2 on the extracted OSM XML with the parameters from the config.
baseline.exclude (optional): CSV of OSM way ids left out of the graph (BASELINE_V2 >= 2.1,
--exclude_ways); each row needs osm_id, reason and source."""
import os
import subprocess
import sys
import time


def run(cfg, xml, out_dir, dry, prov):
    b = cfg["baseline"]
    s = cfg["source"]
    cmd = [sys.executable, b["script"], "--osm_xml", xml, "--output_dir", out_dir,
           "--label", cfg["city"], "--city", cfg.get("city_name", cfg["city"]),
           "--country", cfg.get("country", "Honduras"),
           "--osm_snapshot_date", str(s["snapshot"]),
           "--source_format", f"{s['name']} ({s.get('url', '')}); osmium extract -p {cfg['polygons']['analysis']}; "
                              f"tags-filter {' '.join(cfg['osm'].get('filter', ['w/highway']))}; osmium cat to .osm",
           "--edge_betweenness_sample", str(b["k"]), "--node_betweenness_sample", str(b["k"]),
           "--seed", str(b["seed"]),
           "--calculate_pagerank", str(b.get("pagerank", False)).lower(),
           "--calculate_eigenvector", str(b.get("eigenvector", False)).lower(),
           "--top_n", str(b.get("top_n", 100))]
    if b.get("exclude"):
        if not os.path.exists(b["exclude"]):
            raise SystemExit(f"baseline.exclude not found: {b['exclude']} (run from the project root)")
        cmd += ["--exclude_ways", b["exclude"]]
    shown = " ".join(f'"{c}"' if " " in c else c for c in cmd)
    print(f"  $ {shown}")
    if dry:
        prov.step("BASELINE_V2", shown, note="dry run")
        return
    t = time.time()
    r = subprocess.run(cmd)                     # output streams to the terminal (long run)
    if r.returncode != 0:
        raise SystemExit("BASELINE_V2 failed (see its output above)")
    prov.step("BASELINE_V2", shown, round(time.time() - t, 1))

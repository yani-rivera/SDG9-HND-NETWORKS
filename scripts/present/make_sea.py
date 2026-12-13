"""Make a sea polygon for a coastal city: the area around the city that is not land.

    python scripts/present/make_sea.py --land data/HND/hnd_admin2.shp \
        --around data/CEB/CEB_BUF.geojson --out data/CEB/sea_CEB.gpkg

sea = (box around the analysis polygon, + margin) - (all land polygons, dissolved).
Land = the whole-Honduras adm2 file (OCHA COD-AB); several --land files can be given when the
frame also reaches a neighbouring country. Use it only where everything in the box that is not
in the land files is really sea (true on the north coast; not near a land border unless the
neighbour is given as --land too).

The result is a polygon layer for bridges.water with kind: area. Its accuracy is that of the
land file's coastline (COD-AB, generalised), so piers and the very edge of the shore may not
match OSM exactly. A provenance JSON is written next to the output.
"""

import argparse
import hashlib
import json
import os
import platform
import time

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

SCRIPT_VERSION = "1.0.0"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def frame(around, metric_crs, margin_km):
    """Box around the analysis polygon, widened by margin_km, in metric_crs."""
    g = gpd.read_file(around).to_crs(metric_crs)
    x0, y0, x1, y1 = g.total_bounds
    m = float(margin_km) * 1000
    return box(x0 - m, y0 - m, x1 + m, y1 + m)


def land(paths, metric_crs, fr):
    """All land polygons that touch the frame, dissolved into one geometry."""
    parts = []
    for p in paths:
        g = gpd.read_file(p, bbox=gpd.GeoSeries([fr], crs=metric_crs))   # reprojected to the file's CRS
        if not g.empty:
            parts.append(g.to_crs(metric_crs).geometry)
    if not parts:
        return None
    return gpd.GeoSeries(pd.concat(parts), crs=metric_crs).union_all().buffer(0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--land", nargs="+", required=True, help="land polygon file(s), e.g. the COD-AB adm2")
    ap.add_argument("--around", required=True, help="the city's analysis polygon (stage 0, *_BUF.geojson)")
    ap.add_argument("--out", required=True, help="output GeoPackage, e.g. data/CEB/sea_CEB.gpkg")
    ap.add_argument("--margin_km", type=float, default=20.0, help="extra room around the city (default 20)")
    ap.add_argument("--metric_crs", default="EPSG:32616")
    a = ap.parse_args()
    for p in a.land + [a.around]:
        if not os.path.exists(p):
            raise SystemExit(f"not found: {p} (run from the project root)")

    fr = frame(a.around, a.metric_crs, a.margin_km)
    lnd = land(a.land, a.metric_crs, fr)
    sea = fr if lnd is None else fr.difference(lnd)
    if sea.is_empty:
        raise SystemExit("no sea in the frame: every part of it is land (inland city?)")
    share = sea.area / fr.area
    out = gpd.GeoDataFrame({"kind": ["sea"]}, geometry=[sea], crs=a.metric_crs).to_crs(4326)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    out.to_file(a.out, driver="GPKG", layer="sea")
    print(f"  sea: {share:.0%} of the frame -> {a.out}")

    prov = {"stage": "make_sea", "script_version": SCRIPT_VERSION,
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
            "land": [{"path": p, "sha256": sha256(p)} for p in a.land],
            "around": {"path": a.around, "sha256": sha256(a.around)},
            "margin_km": a.margin_km, "metric_crs": a.metric_crs,
            "sea_share_of_frame": round(share, 4), "output": a.out,
            "method": "box around the analysis polygon (+ margin) minus the dissolved land polygons"}
    p = os.path.splitext(a.out)[0] + "_provenance.json"
    with open(p, "w", encoding="utf-8") as f:
        json.dump(prov, f, indent=2, ensure_ascii=False)
    print("  provenance:", p)


if __name__ == "__main__":
    main()

"""Poster with several cities side by side, each street network in a circle (same scale).

Each city is read through its own present config (same inputs, same classes logic), so a
city looks the same here as in its own poster and viewer. Classes are computed within each
city: compare cities by class, not by value.

Run from the project root:
    python scripts/present/poster_cities.py --config config/poster_cities.yaml
"""
import argparse
import json
import os
import platform
import sys
import time

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import yaml
from matplotlib.collections import LineCollection
from matplotlib.colors import to_rgb
from shapely.geometry import Point

sys.path.insert(0, os.path.dirname(__file__))
import classes                      # noqa: E402
import config as C                  # noqa: E402
import load                         # noqa: E402
from prov import SCRIPT_VERSION, _pkg_versions, sha256   # noqa: E402

THEMES = {
    "light": {"background": "#f7f3ec", "ink": "#3a332b", "muted": "#8a8174"},
    "dark": {"background": "#05070d", "ink": "#e8e4da", "muted": "#7d8596"},
}


class _Prov:
    """Collects what load.py reports for one city (inputs, stats, warnings)."""
    def __init__(self):
        self.inputs, self.stats, self.warnings = {}, {}, []

    def input(self, label, path):
        if path and os.path.exists(path):
            self.inputs[label] = {"path": path, "sha256": sha256(path)}

    def stat(self, k, v):
        self.stats[k] = v

    def warn(self, msg):
        print("  WARNING:", msg, file=sys.stderr)
        self.warnings.append(msg)


def dms(lon, lat):
    def one(v, pos, neg):
        h = pos if v >= 0 else neg
        v = abs(v)
        d = int(v)
        m = int((v - d) * 60)
        s = round(((v - d) * 60 - m) * 60)
        if s == 60:
            m, s = m + 1, 0
        return f"{d}°{m:02d}'{s:02d}\"{h}"
    return f"{one(lat, 'N', 'S')}   {one(lon, 'E', 'W')}"


def spaced(text, gap=" "):
    return gap.join(text)            # letter spacing; keeps Ñ, accents as they are


def ramp(color, bg, n, start=0.72):
    """n colours from close to the background (start = share of background) to the full colour."""
    c, b = np.array(to_rgb(color)), np.array(to_rgb(bg))
    return [tuple(b * t + c * (1 - t)) for t in np.linspace(start, 0.0, n)]


def city_layer(cc, prov):
    cfg = C.load_config(cc["config"])
    crs = cfg["area"].get("metric_crs", "EPSG:32616")
    flag = (cfg.get("export") or {}).get("flag_column", "in_report_area")
    e = load.load_edges(cfg, prov)
    load.flag_report_area(e, cfg, crs, prov)
    m = cfg["inputs"]["metric"]
    b, log = classes.breaks(e.loc[e[flag], m], cfg)          # classes within this city
    e["cls_ix"] = classes.classify(e[m], b, log)
    if cc.get("center"):
        lon, lat = cc["center"]
    else:
        c = gpd.read_file(cfg["area"]["report_boundary"]).to_crs(crs).union_all().centroid
        c = gpd.GeoSeries([c], crs=crs).to_crs(4326).iloc[0]
        lon, lat = c.x, c.y
    ctr = gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(crs).iloc[0]
    r = float(cc.get("radius_km", 8)) * 1000
    circle = ctr.buffer(r, 256)
    em = e.to_crs(crs)
    em = em[em.intersects(circle)].copy()
    em["geometry"] = em.geometry.intersection(circle)
    em["geometry"] = em.geometry.translate(-ctr.x, -ctr.y)   # centre at 0,0
    prov.stat("edges_in_circle", int(len(em)))
    return cfg, em, (lon, lat), r


def segments(geoms):
    out = []
    for g in geoms:
        if g is None or g.is_empty:
            continue
        for part in getattr(g, "geoms", [g]):
            if part.geom_type == "LineString":
                out.append(np.asarray(part.coords)[:, :2])
    return out


def make(pc, cfg_path):
    th = dict(THEMES[pc.get("theme", "light")])
    th.update({k: pc[k] for k in ("background", "ink", "muted") if k in pc})
    bg, ink, muted = th["background"], th["ink"], th["muted"]
    cities = pc["cities"]
    n_cls = None
    rec = {"stage": "poster_cities", "script_version": SCRIPT_VERSION,
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
           "packages": _pkg_versions(), "config_path": cfg_path, "config_sha256": sha256(cfg_path),
           "inspired_by": pc.get("inspired_by"),
           "cities": [], "outputs": []}

    layers = []
    for cc in cities:
        print(f"  {cc['name']}")
        p = _Prov()
        cfg, em, ll, r = city_layer(cc, p)
        n_cls = int((cfg.get("classes") or {}).get("n", 6))
        layers.append((cc, cfg, em, ll, r))
        rec["cities"].append({"name": cc["name"], "config": cc["config"], "config_sha256": sha256(cc["config"]),
                              "osm_source": cfg["inputs"]["osm_source"],
                              "osm_snapshot_date": str(cfg["inputs"]["osm_snapshot_date"]),
                              "center_lonlat": [round(ll[0], 5), round(ll[1], 5)], "radius_m": r,
                              "inputs": p.inputs, "stats": p.stats, "warnings": p.warnings})

    k = len(layers)
    W = float(pc.get("width_in", 24))
    H = float(pc.get("height_in", W / k * 1.55 if k > 1 else W * 1.35))
    fig = plt.figure(figsize=(W, H), facecolor=bg)
    rmax = max(L[4] for L in layers)
    same = pc.get("same_scale", True)
    widths = pc.get("widths") or [0.15, 0.25, 0.4, 0.65, 1.0, 1.6]
    top, map_h = 0.84, 0.58
    for i, (cc, cfg, em, ll, r) in enumerate(layers):
        x0 = i / k + 0.02
        ax = fig.add_axes([x0, top - map_h, 1 / k - 0.04, map_h])
        ax.set_facecolor(bg)
        ax.set_aspect("equal")
        ax.axis("off")
        lim = rmax if same else r
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
        col = cc.get(f"color_{pc.get('theme', 'light')}") or cc.get("color", ink)
        cols = ramp(col, bg, n_cls, float(pc.get("ramp_start", 0.72)))
        for c_ix in range(n_cls):                             # low classes first, corridors on top
            sub = em[em["cls_ix"] == c_ix]
            segs = segments(sub.geometry)
            if segs:
                ax.add_collection(LineCollection(segs, colors=[cols[c_ix]],
                                                 linewidths=widths[min(c_ix, len(widths) - 1)] * float(pc.get("line_scale", 1.0)),
                                                 capstyle="round", joinstyle="round"))
        ax.add_patch(plt.Circle((0, 0), r, fill=False, lw=0.6, color=muted, alpha=float(pc.get("ring_alpha", 0))))
        cx = x0 + (1 / k - 0.04) / 2
        y = top - map_h - 0.035
        fig.text(cx, y, spaced(cc["name"].upper()), ha="center", va="top", color=col,
                 fontsize=float(pc.get("name_size", 30)), fontweight="bold")
        fig.text(cx, y - 0.045, f"—  {spaced(cc.get('country', 'HONDURAS').upper())}  —", ha="center", va="top",
                 color=ink, fontsize=float(pc.get("name_size", 30)) * 0.42)
        fig.text(cx, y - 0.072, dms(*ll), ha="center", va="top", color=muted,
                 fontsize=float(pc.get("name_size", 30)) * 0.38)
        if cc.get("note"):
            fig.text(cx, y - 0.098, cc["note"], ha="center", va="top", color=muted,
                     fontsize=float(pc.get("name_size", 30)) * 0.36, style="italic")

    if pc.get("title"):
        fig.text(0.5, 0.955, spaced(pc["title"].upper()), ha="center", va="top", color=ink,
                 fontsize=float(pc.get("title_size", 34)))
    if pc.get("subtitle"):
        fig.text(0.5, 0.915, pc["subtitle"], ha="center", va="top", color=muted,
                 fontsize=float(pc.get("title_size", 34)) * 0.45)
    scale_note = (f"Same scale · each circle {rmax / 1000:.0f} km radius" if same else "Circles not to the same scale")
    foot = [scale_note + " · line weight and colour: edge betweenness class within each city (6 = highest)",
            "Compare cities by class, not by value. " + (pc.get("credits") or "").strip()]
    snaps = " · ".join(f"{c['name']}: OSM {c['osm_snapshot_date']}" for c in rec["cities"])
    foot.append("Road data © OpenStreetMap contributors (ODbL 1.0) · " + snaps)
    if pc.get("inspired_by"):
        foot.append(str(pc["inspired_by"]).strip())
    fig.text(0.03, 0.03, "\n".join(foot), ha="left", va="bottom", color=muted, fontsize=W * 0.42, linespacing=1.6)
    sig = pc.get("signature") or {}
    if sig.get("author"):
        fig.text(0.97, 0.03, f"Map: {sig['author']} · ORCID {sig.get('orcid', '')}", ha="right", va="bottom",
                 color=muted, fontsize=W * 0.42)
    logo = sig.get("logo")
    if logo and os.path.exists(logo):
        img = plt.imread(logo)
        lw = 0.05
        lh = lw * W / H * img.shape[0] / img.shape[1]
        lax = fig.add_axes([0.97 - lw, 0.05, lw, lh])
        lax.imshow(img)
        lax.axis("off")

    out = pc.get("output", {}).get("dir", "output/poster_cities")
    os.makedirs(out, exist_ok=True)
    stem = pc.get("output", {}).get("name", "poster_cities") + f"_{pc.get('theme', 'light')}"
    for fmt in pc.get("formats", ["png", "pdf"]):
        p = os.path.join(out, f"{stem}.{fmt}")
        fig.savefig(p, dpi=int(pc.get("dpi", 300)), facecolor=bg)
        rec["outputs"].append(p)
        print("  ->", p)
    plt.close(fig)
    rec["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    p = os.path.join(out, f"provenance_{stem}.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=2, ensure_ascii=False, default=str)
    print("  provenance:", p)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--theme", default=None, help="override: light or dark")
    a = ap.parse_args()
    with open(a.config, encoding="utf-8") as fh:
        pc = yaml.safe_load(fh)
    for key in ("cities",):
        if not pc.get(key):
            raise SystemExit(f"{a.config}: needs '{key}'")
    for cc in pc["cities"]:
        for k in ("config", "name"):
            if k not in cc:
                raise SystemExit(f"{a.config}: each city needs '{k}'")
    themes = [a.theme] if a.theme else (pc.get("themes") or [pc.get("theme", "light")])
    for t in themes:
        if t not in THEMES:
            raise SystemExit(f"theme '{t}': light or dark")
        q = dict(pc)
        q.update(pc.get("theme_overrides", {}).get(t, {}))
        q["theme"] = t
        print(f"[poster_cities] {t}")
        make(q, a.config)


if __name__ == "__main__":
    main()

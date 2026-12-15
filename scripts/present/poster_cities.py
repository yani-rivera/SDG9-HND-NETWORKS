"""Poster with several cities side by side, each street network in a circle (same scale).

subject: streets (default) draws each network by betweenness class. subject: bridges draws the
streets faint, the rivers, and every bridge as a dot, sized by its share of the shortest routes
(ranked within its city) and shaped by what it crosses, as on the city bridge maps. The bridges
are read from each city's bridge_groups_<ID>.csv (written by present.py), so nothing is recomputed.

Each city is read through its own present config (same inputs, same classes logic), so a
city looks the same here as in its own poster and viewer. Classes are computed within each
city: compare cities by class, not by value.

Run from the project root:
    python scripts/present/poster_cities.py --config config/poster_cities.yaml
    python scripts/present/poster_cities.py --config config/poster_cities.yaml --subject bridges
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
        self.rec = {}                                   # bridges.load_water records water origins here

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


SEA_DEFAULT = {"light": "#dfe4e2", "dark": "#0e1622"}   # quiet sea: a shade off the paper, not a feature

def ramp(color, bg, n, start=0.72):
    """n colours from close to the background (start = share of background) to the full colour."""
    c, b = np.array(to_rgb(color)), np.array(to_rgb(bg))
    return [tuple(b * t + c * (1 - t)) for t in np.linspace(start, 0.0, n)]


def _mix(a, b, t):
    """Colour t of the way from a to b."""
    a, b = np.array(to_rgb(a)), np.array(to_rgb(b))
    return tuple(a * (1 - t) + b * t)


def _lum(c):
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in to_rgb(c)]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contrast_ratio(a, b):
    """WCAG contrast ratio of two colours (1 to 21)."""
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def readable(col, bg, ink, target=4.5):
    """col, moved toward ink just enough to reach the target contrast on bg (4.5:1 = WCAG AA for
    text). Colours that already pass come back unchanged."""
    if contrast_ratio(col, bg) >= target:
        return col
    for t in np.linspace(0.05, 1.0, 20):
        c = _mix(col, ink, t)
        if contrast_ratio(c, bg) >= target:
            return c
    return ink


def cite_line(pc, prov_warn=None):
    """'How to cite: ...' for the footer. pc['cite'] (text) wins; else built from the repo's
    CITATION.cff (pc['citation_cff'], default CITATION.cff): authors, year, title, version, DOI.
    pc['cite'] = false turns it off."""
    if pc.get("cite") is False:
        return None
    if pc.get("cite"):
        return "How to cite: " + str(pc["cite"]).strip()
    path = pc.get("citation_cff", "CITATION.cff")
    if not os.path.exists(path):
        if prov_warn:
            prov_warn(f"{path} not found; poster drawn without a 'How to cite' line (set cite: or citation_cff:)")
        return None
    with open(path, encoding="utf-8") as fh:
        cff = yaml.safe_load(fh) or {}
    names = []
    for a in cff.get("authors") or []:
        fam, giv = a.get("family-names", ""), a.get("given-names", "")
        ini = " ".join(w[0] + "." for w in str(giv).split() if w)
        names.append(f"{fam}, {ini}".strip(", ") if fam else a.get("name", ""))
    year = str(cff.get("date-released", ""))[:4] or time.strftime("%Y")
    parts = [join_names([n for n in names if n], "&") or None, f"({year})", cff.get("title"),
             f"(v{cff['version']})" if cff.get("version") else None,
             f"https://doi.org/{cff['doi']}" if cff.get("doi") else None]
    return "How to cite: " + " ".join(str(x) for x in parts if x)


def bridge_layer(cfg, cc, ctr, circle, crs, prov):
    """Bridges and rivers of one city inside its circle, centred at 0,0.
    Bridges: the city's bridge_groups_<ID>.csv from present.py (same grouping, names and crossing
    types as its bridge map); dot size = rank among all the city's bridges. Rivers: the line
    sources of the city's bridges.water (their origin is required and recorded)."""
    import pandas as pd
    import bridges as B
    aid = cfg["area"]["id"]
    path = os.path.join((cfg.get("output") or {}).get("dir", f"output/present_{aid}"), f"bridge_groups_{aid}.csv")
    if not os.path.exists(path):
        prov.warn(f"{cc['name']}: {path} not found (run present.py for this city first); drawn without bridges")
        return None, [], None
    prov.input("bridge_groups", path)
    t = pd.read_csv(path, encoding="utf-8-sig")
    miss = {"lon", "lat", "crosses", "btw_length_weighted", "rank"} - set(t.columns)
    if miss:
        prov.warn(f"{cc['name']}: {path} lacks {sorted(miss)}; drawn without bridges")
        return None, [], None
    pts = gpd.GeoSeries(gpd.points_from_xy(t["lon"], t["lat"]), crs=4326).to_crs(crs)
    pct = np.log10(t["btw_length_weighted"].clip(lower=1e-12)).rank(pct=True).fillna(0).values
    b = pd.DataFrame({"x": pts.x.values - ctr.x, "y": pts.y.values - ctr.y,
                      "kind": t["crosses"].astype(str).values, "p": pct, "rank": t["rank"].values})
    b = b[pts.within(circle).values]
    counts = {"bridges": int(len(t)), "water": int((t["crosses"] == "water").sum()),
              "road": int((t["crosses"] == "road").sum())}
    prov.stat("bridges_city", counts)
    prov.stat("bridges_in_circle", int(len(b)))
    water = []
    srcs = [w for w in ((cfg.get("bridges") or {}).get("water") or []) if w.get("kind", "line") == "line"]
    if srcs:
        box = tuple(gpd.GeoSeries([circle], crs=crs).to_crs(4326).total_bounds)
        for _, g in B.load_water(srcs, box, crs, prov):
            g = g[g.intersects(circle)]
            if len(g):
                water.append(g.geometry.intersection(circle).translate(-ctr.x, -ctr.y))
    else:
        prov.warn(f"{cc['name']}: no bridges.water lines in its present config; drawn without rivers")
    return b, water, counts


def draw_bridges(ax, b, col, bg, bp):
    """Dots as on the city bridge maps: filled = over water, ring = over a road, small = other;
    strongest drawn last."""
    if b is None or b.empty:
        return
    s_min, s_max = map(float, bp.get("dot_sizes", [6, 110]))
    soft = _mix(bg, col, float(bp.get("other_strength", 0.75)))
    b = b.sort_values("p")
    sz = s_min + (s_max - s_min) * b["p"].values ** 1.5
    kinds = b["kind"].values
    for kind in ("other", "road", "water"):
        m = np.isin(kinds, ["water", "road"], invert=True) if kind == "other" else kinds == kind
        if not m.any():
            continue
        x, y, s_ = b["x"].values[m], b["y"].values[m], sz[m]
        if kind == "water":
            ax.scatter(x, y, s=s_, color=col, edgecolors=bg, linewidths=0.5, zorder=4)
        elif kind == "road":
            ax.scatter(x, y, s=s_, facecolors=bg, edgecolors=col, linewidths=1.1, zorder=4)
        else:
            ax.scatter(x, y, s=s_ * 0.6, color=soft, edgecolors=bg, linewidths=0.3, zorder=3)


def bridge_legend(fig, pc, bp, bg, ink, muted, ns, y, water_col):
    """Key for the bridges poster, in neutral ink (each city has its own colour), in two rows so
    the two scales read apart: what a dot crosses (its shape) and how many routes cross it (its
    size). Each row starts with its own label. Centred at figure height y (first row)."""
    from matplotlib.lines import Line2D
    s_min, s_max = map(float, bp.get("dot_sizes", [6, 110]))
    ms_big = s_max ** 0.5                              # scatter s is points²; markersize is points
    ms_mid = ((s_min + s_max) / 2) ** 0.5
    ms_small = max(s_min ** 0.5, 2.0)
    soft = _mix(bg, ink, float(bp.get("other_strength", 0.75)))
    fs = ns * float(bp.get("legend_size", 0.55))
    row_gap = float(bp.get("legend_row_gap_in", 0.42)) / fig.get_figheight()
    lead_col = readable(muted, bg, ink)
    rows = [
        (bp.get("legend_label_crosses", "What it crosses"),
         [Line2D([], [], lw=0, marker="o", ms=ms_mid, color=ink, mec=bg, mew=0.6, label="water"),
          Line2D([], [], lw=0, marker="o", ms=ms_mid, color=bg, mec=ink, mew=1.4, label="a road (overpass)"),
          Line2D([], [], lw=0, marker="o", ms=ms_mid * 0.75, color=soft, mec=bg, mew=0.4,
                 label="other (ravine, or water not in the data)"),
          Line2D([], [], color=water_col, lw=2.4, label="rivers")]),
        (bp.get("legend_label_size", "Dot size"),
         [Line2D([], [], lw=0, marker="o", ms=ms_small, color=ink, mec=bg, mew=0.4, label="fewer routes cross it"),
          Line2D([], [], lw=0, marker="o", ms=ms_mid, color=ink, mec=bg, mew=0.5, label=" "),
          Line2D([], [], lw=0, marker="o", ms=ms_big, color=ink, mec=bg, mew=0.6, label="more routes cross it")]),
    ]
    renderer = fig.canvas.get_renderer()
    inv = fig.transFigure.inverted()
    legs, leads = [], []
    for i, (lead, h) in enumerate(rows):                # place, then measure
        yy = y - i * row_gap
        leg = fig.legend(handles=h, loc="center left", bbox_to_anchor=(0.0, yy), ncol=len(h),
                         frameon=False, fontsize=fs, labelcolor=ink, handlelength=1.4,
                         columnspacing=1.6, handletextpad=0.5, borderaxespad=0, borderpad=0)
        t = fig.text(0.0, yy, lead.upper(), ha="right", va="center", color=lead_col,
                     fontsize=fs * 0.82, fontweight="bold")
        legs.append(leg)
        leads.append(t)
    lw = max(t.get_window_extent(renderer).transformed(inv).width for t in leads)
    gw = max(L.get_window_extent(renderer).transformed(inv).width for L in legs)
    pad = 0.012
    x0 = 0.5 - (lw + pad + gw) / 2 + lw + pad           # labels | rows, the whole block centred
    for i, (leg, t) in enumerate(zip(legs, leads)):     # one left edge for every row
        yy = y - i * row_gap
        leg.set_bbox_to_anchor((x0, yy), transform=fig.transFigure)
        t.set_x(x0 - pad)
    return legs


def streets_legend(fig, pc, bg, ink, muted, ns, y, n_cls, widths):
    """Key for the streets poster, in neutral ink (each city has its own colour): the classes as
    lines from thin and faint (fewest routes) to thick and strong (most), as drawn in every
    circle. Same style as the bridges key; centred at figure height y."""
    from matplotlib.lines import Line2D
    cols = ramp(ink, bg, n_cls, float(pc.get("ramp_start", 0.72)))
    scale = float(pc.get("line_scale", 1.0)) * float(pc.get("legend_line_scale", 2.0))  # visible at key size
    h = [Line2D([], [], color=cols[c_ix], lw=widths[min(c_ix, len(widths) - 1)] * scale,
                solid_capstyle="round", label=" ") for c_ix in range(n_cls)]
    fs = ns * float(pc.get("legend_size", 0.55))
    renderer = fig.canvas.get_renderer()
    inv = fig.transFigure.inverted()
    leg = fig.legend(handles=h, loc="center left", bbox_to_anchor=(0.0, y), ncol=len(h), frameon=False,
                     fontsize=fs, labelcolor=ink, handlelength=2.2, columnspacing=0.5, handletextpad=0.0,
                     borderaxespad=0, borderpad=0)
    lead = fig.text(0.0, y, str(pc.get("legend_label", "Routes along the street")).upper(), ha="right",
                    va="center", color=readable(muted, bg, ink), fontsize=fs * 0.82, fontweight="bold")
    low = fig.text(0.0, y, pc.get("legend_low", "fewer routes"), ha="right", va="center", color=ink, fontsize=fs)
    high = fig.text(0.0, y, pc.get("legend_high", "more routes"), ha="left", va="center", color=ink, fontsize=fs)
    w = lambda a: a.get_window_extent(renderer).transformed(inv).width
    pad, gap = 0.012, 0.008                              # label | low ── lines ── high
    total = w(lead) + pad + w(low) + gap + w(leg) + gap + w(high)
    x_low = 0.5 - total / 2 + w(lead) + pad + w(low)     # right edge of 'fewer routes'
    lead.set_x(x_low - w(low) - pad)
    low.set_x(x_low)
    leg.set_bbox_to_anchor((x_low + gap, y), transform=fig.transFigure)
    high.set_x(x_low + gap + w(leg) + gap)
    return leg


def city_layer(cc, prov, subject="streets"):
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
    em.attrs["sea"] = None
    if cc.get("sea"):                                        # optional: sea polygon (make_sea.py)
        if not os.path.exists(cc["sea"]):
            prov.warn(f"{cc['name']}: sea file not found: {cc['sea']}; drawn without the sea")
        else:
            sea = gpd.read_file(cc["sea"]).to_crs(crs).union_all().intersection(circle)
            if not sea.is_empty:
                em.attrs["sea"] = gpd.GeoSeries([sea], crs=crs).translate(-ctr.x, -ctr.y)
                prov.inputs["sea"] = {"path": cc["sea"], "sha256": sha256(cc["sea"])}
                prov.stat("sea_share_of_circle", round(sea.area / circle.area, 3))
    em.attrs["terrain"] = em.attrs["features"] = None
    if cc.get("terrain"):                                    # optional: soft relief (terrain.py)
        import terrain as T
        em.attrs["terrain"] = T.load_relief(cc["terrain"], ctr, r, crs, prov, cc["name"])
    if cc.get("features"):                                   # optional: names of natural features
        import terrain as T
        pts = T.feature_points(cc["features"], ctr, crs)
        for x, y, f in pts:                                  # a name outside the circle floats on the paper
            if (x * x + y * y) ** 0.5 > r * 0.92:
                prov.warn(f"{cc['name']}: feature '{f['name']}' is {((x * x + y * y) ** 0.5) / 1000:.1f} km "
                          f"from the centre, at or past the circle edge ({r / 1000:.0f} km); move it inward")
        em.attrs["features"] = pts
    em.attrs["bridges"], em.attrs["water"], em.attrs["bridge_counts"] = None, [], None
    if subject == "bridges":
        em.attrs["bridges"], em.attrs["water"], em.attrs["bridge_counts"] = bridge_layer(cfg, cc, ctr, circle, crs, prov)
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




NUMBER_WORDS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
                "Ten", "Eleven", "Twelve"]
DEFAULT_TITLE = "{n_word} {city_word}, Many Paths"
DEFAULT_SUBTITLE = "Betweenness centrality: the streets most shortest routes pass through, in {cities}"
DEFAULT_TITLE_BRIDGES = "{n_word} {city_word}, Many Crossings"
DEFAULT_SUBTITLE_BRIDGES = "Bridges and the routes that cross them in {cities}"


def join_names(names, last="and"):
    """['A'] -> 'A'; ['A', 'B'] -> 'A and B'; ['A', 'B', 'C'] -> 'A, B and C'."""
    names = [str(n) for n in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + f" {last} " + names[-1]


def titles(pc, names, subject="streets"):
    """Title and subtitle from the config, filled in from the city list, so they follow the
    number of cities. Placeholders: {n} (4), {n_word} (Four), {city_word} (City / Cities),
    {cities} (A, B, C and D).
    Without a title/subtitle in the config, the defaults above are used; false = none."""
    n = len(names)
    fill = {"n": n, "n_word": NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else str(n),
            "cities": join_names(names, pc.get("cities_join", "and")),
            "city_word": "City" if n == 1 else "Cities"}
    out = []
    src = (pc.get("bridges") or {}) if subject == "bridges" else pc     # bridges: own title in bridges:
    defaults = ((DEFAULT_TITLE_BRIDGES, DEFAULT_SUBTITLE_BRIDGES) if subject == "bridges"
                else (DEFAULT_TITLE, DEFAULT_SUBTITLE))
    for key, default in zip(("title", "subtitle"), defaults):
        t = src.get(key, default)
        if t in (None, False, ""):
            out.append(None)
            continue
        try:
            out.append(str(t).format(**fill))
        except (KeyError, IndexError, ValueError) as err:
            raise SystemExit(f"poster_cities: {key} {t!r}: unknown placeholder ({err}); "
                             "use {n}, {n_word}, {city_word} or {cities}")
    return out[0], out[1]

def _label_block(fig, x, y, cc, ll, col, ink, muted, ns, ha="center", extra=None):
    """Name, country, coordinates and note as one block centred at (x, y) in figure fractions.
    Spacing is in points, so the block looks the same whatever the poster height."""
    from matplotlib.transforms import offset_copy
    small = readable(muted, fig.get_facecolor(), ink)        # grey text, but never below 4.5:1
    lines = [(spaced(cc["name"].upper()), col, ns, {"fontweight": "bold"}),
             (f"—  {spaced(cc.get('country', 'HONDURAS').upper())}  —", ink, ns * 0.46, {}),
             (dms(*ll), small, ns * 0.44, {})]
    if cc.get("note"):
        lines.append((cc["note"], small, ns * 0.44, {"style": "italic"}))
    if extra:
        lines.append((extra, ink, ns * 0.44, {}))
    gaps = [ns * 1.6, ns * 1.05, ns * 0.98, ns * 0.95]       # points from each line to the next
    total = sum(gaps[:len(lines) - 1])
    off = total / 2                                          # start above the centre, end below it
    for j, (text, colr, fs, kw) in enumerate(lines):
        tr = offset_copy(fig.transFigure, fig=fig, x=0, y=off, units="points")
        fig.text(x, y, text, ha=ha, va="center", color=colr, fontsize=fs, transform=tr, **kw)
        if j < len(gaps):
            off -= gaps[j]

def make(pc, cfg_path):
    th = dict(THEMES[pc.get("theme", "light")])
    th.update({k: pc[k] for k in ("background", "ink", "muted") if k in pc})
    bg, ink, muted = th["background"], th["ink"], th["muted"]
    cities = pc["cities"]
    subject = pc.get("subject", "streets")
    bp = pc.get("bridges") or {}
    theme = pc.get("theme", "light")
    n_cls = None
    rec = {"stage": "poster_cities", "script_version": SCRIPT_VERSION,
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
           "packages": _pkg_versions(), "config_path": cfg_path, "config_sha256": sha256(cfg_path),
           "inspired_by": pc.get("inspired_by"), "subject": subject,
           "cities": [], "outputs": []}

    layers = []
    for cc in cities:
        print(f"  {cc['name']}")
        p = _Prov()
        cfg, em, ll, r = city_layer(cc, p, subject)
        n_cls = int((cfg.get("classes") or {}).get("n", 6))
        layers.append((cc, cfg, em, ll, r))
        rec["cities"].append({"name": cc["name"], "config": cc["config"], "config_sha256": sha256(cc["config"]),
                              "osm_source": cfg["inputs"]["osm_source"],
                              "osm_snapshot_date": str(cfg["inputs"]["osm_snapshot_date"]),
                              "center_lonlat": [round(ll[0], 5), round(ll[1], 5)], "radius_m": r,
                              "inputs": p.inputs, "stats": p.stats, "warnings": p.warnings})

    k = len(layers)
    layout = str(pc.get("layout", "horizontal")).lower()
    if layout not in ("horizontal", "vertical"):
        raise SystemExit(f"layout must be horizontal or vertical, not {layout!r}")
    vertical = layout == "vertical"
    W = float(pc.get("width_in", 18 if vertical else 24))
    if vertical:                                             # one row per city: circle + text beside it
        if subject == "bridges":
            head_default = 2.9 if (pc.get("bridges") or {}).get("legend", True) else 2.4
        else:
            head_default = 2.6 if pc.get("legend", True) else 2.4
        head_in = float(pc.get("header_in", head_default))
        foot_in = float(pc.get("footer_in", 2.1))
        row_in = float(pc.get("row_in", W * 0.46))
        H = float(pc.get("height_in", head_in + foot_in + k * row_in))
    else:
        H = float(pc.get("height_in", W / k * 1.55 if k > 1 else W * 1.35))
    fig = plt.figure(figsize=(W, H), facecolor=bg)
    rmax = max(L[4] for L in layers)
    same = pc.get("same_scale", True)
    widths = pc.get("widths") or [0.15, 0.25, 0.4, 0.65, 1.0, 1.6]
    ns = float(pc.get("name_size", 30))
    top, map_h = 0.84, 0.58
    legend_water = None
    for i, (cc, cfg, em, ll, r) in enumerate(layers):
        if vertical:
            d_in = row_in * float(pc.get("circle_frac", 0.9))          # circle diameter (inches)
            yc_in = H - head_in - (i + 0.5) * row_in                    # row centre, from the bottom
            left = not (pc.get("alternate", True) and i % 2)            # zig-zag: left, right, left...
            xc_in = W * (0.30 if left else 0.70)
            ax = fig.add_axes([(xc_in - d_in / 2) / W, (yc_in - d_in / 2) / H, d_in / W, d_in / H])
        else:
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
        if em.attrs.get("sea") is not None:                  # sea under the streets, same scale
            sea_col = pc.get(f"sea_{pc.get('theme', 'light')}") or \
                (SEA_DEFAULT["dark"] if sum(to_rgb(bg)) / 3 < 0.5 else SEA_DEFAULT["light"])
            em.attrs["sea"].plot(ax=ax, color=sea_col, linewidth=0, zorder=0)
        if em.attrs.get("terrain") is not None:              # relief under the streets
            import terrain as T
            T.draw(ax, em.attrs["terrain"], bg, ink, float(cc["terrain"].get("strength", 0.45)), r)
        extra = None
        if subject == "bridges":                              # faint streets, rivers, bridge dots
            light = sum(to_rgb(bg)) / 3 >= 0.5
            street_col = _mix(bg, ink, float(bp.get("street_strength", 0.22)))
            ax.add_collection(LineCollection(segments(em.geometry), colors=[street_col],
                                             linewidths=float(bp.get("street_width", 0.3)),
                                             capstyle="round", joinstyle="round", zorder=1))
            water_col = bp.get(f"water_{theme}") or (_mix(bg, "#4f86b0", 0.55) if light else _mix(bg, "#5a93bf", 0.6))
            legend_water = water_col
            for g in em.attrs.get("water") or []:
                ax.add_collection(LineCollection(segments(g), colors=[water_col],
                                                 linewidths=float(bp.get("water_width", 0.9)),
                                                 capstyle="round", zorder=2))
            bcol = cc.get(f"bridge_color_{theme}") or col
            import bridges as B
            # a dot sits on its river: warn only when both hue and lightness are close to the water
            if em.attrs.get("water") and B._hue_gap(bcol, water_col) < float(bp.get("water_hue_gap_deg", 30)) \
                    and B.contrast(bcol, water_col) < float(bp.get("water_min_contrast", 3.0)):
                msg = (f"{cc['name']}: bridge colour {bcol} is close to the water colour "
                       f"(hue and lightness); set bridge_color_{theme} for this city")
                print("  WARNING:", msg, file=sys.stderr)
                rec["cities"][i]["warnings"].append(msg)
            draw_bridges(ax, em.attrs.get("bridges"), bcol, bg, bp)
            bc_ = em.attrs.get("bridge_counts")
            if bc_:
                extra = f"{bc_['bridges']:,} bridges · {bc_['water']:,} over water · {bc_['road']:,} over roads"
        else:
            for c_ix in range(n_cls):                         # low classes first, corridors on top
                sub = em[em["cls_ix"] == c_ix]
                segs = segments(sub.geometry)
                if segs:
                    ax.add_collection(LineCollection(segs, colors=[cols[c_ix]],
                                                     linewidths=widths[min(c_ix, len(widths) - 1)] * float(pc.get("line_scale", 1.0)),
                                                     capstyle="round", joinstyle="round"))
        ax.add_patch(plt.Circle((0, 0), r, fill=False, lw=0.6, color=muted, alpha=float(pc.get("ring_alpha", 0))))
        if em.attrs.get("features"):                         # mountain / river / sea names, on top
            import terrain as T
            T.draw_features(ax, em.attrs["features"], muted, bg, ns, spaced)
        if vertical:                                          # text block beside the circle, centred on it
            tx = (W * (0.73 if left else 0.27)) / W
            _label_block(fig, tx, yc_in / H, cc, ll, col, ink, muted, ns, ha="center", extra=extra)
            continue
        cx = x0 + (1 / k - 0.04) / 2
        y = top - map_h - 0.035
        fig.text(cx, y, spaced(cc["name"].upper()), ha="center", va="top", color=col,
                 fontsize=ns, fontweight="bold")
        fig.text(cx, y - 0.045, f"—  {spaced(cc.get('country', 'HONDURAS').upper())}  —", ha="center", va="top",
                 color=ink, fontsize=ns * 0.42)
        fig.text(cx, y - 0.072, dms(*ll), ha="center", va="top", color=readable(muted, bg, ink),
                 fontsize=ns * 0.38)
        if cc.get("note"):
            fig.text(cx, y - 0.098, cc["note"], ha="center", va="top", color=readable(muted, bg, ink),
                     fontsize=ns * 0.36, style="italic")
        if extra:
            fig.text(cx, y - (0.124 if cc.get("note") else 0.098), extra, ha="center", va="top", color=ink,
                     fontsize=ns * 0.36)

    # header and footer: fixed distances from the edges (inches), so both layouts read the same
    def fy(inches_from_top):
        return 1 - inches_from_top / H
    title_y, sub_y = (fy(0.55), fy(1.35)) if vertical else (0.955, 0.915)
    foot_y, logo_y = (0.45 / H, 0.95 / H) if vertical else (0.03, 0.05)
    title, subtitle = titles(pc, [c["name"] for c in rec["cities"]], subject)
    rec["title"], rec["subtitle"] = title, subtitle
    if title:
        fig.text(0.5, title_y, spaced(title.upper()), ha="center", va="top", color=ink,
                 fontsize=float(pc.get("title_size", 34)))
    if subtitle:
        fig.text(0.5, sub_y, subtitle, ha="center", va="top",       # subtitle_color: muted | ink | a colour
                 color={"muted": muted, "ink": ink}.get(pc.get("subtitle_color", "ink"), pc.get("subtitle_color", "ink")),
                 fontsize=float(pc.get("subtitle_size", float(pc.get("title_size", 34)) * 0.5)))
    if subject == "bridges" and bp.get("legend", True):    # the key: symbols, sizes, rivers
        ly = bp.get("legend_y_in")
        y_leg = fy(float(ly)) if ly is not None else (fy(1.95) if vertical else 0.875)
        bridge_legend(fig, pc, bp, bg, ink, muted, ns, y_leg,
                      legend_water or (_mix(bg, "#4f86b0", 0.55) if sum(to_rgb(bg)) / 3 >= 0.5 else _mix(bg, "#5a93bf", 0.6)))
    if subject == "streets" and pc.get("legend", True):   # the key: classes as lines
        ly = pc.get("legend_y_in")
        y_leg = fy(float(ly)) if ly is not None else (fy(1.95) if vertical else 0.875)
        streets_legend(fig, pc, bg, ink, muted, ns, y_leg, n_cls, widths)
    scale_note = (f"Same scale · each circle {rmax / 1000:.0f} km radius" if same else "Circles not to the same scale")
    if subject == "bridges":
        foot = [scale_note + " · dot size: share of the shortest routes that cross the bridge, ranked within each city",
                "Bridges and their crossing type as on each city's bridge map. " + (pc.get("credits") or "").strip()]
    else:
        foot = [scale_note + " · line weight and colour: edge betweenness class within each city (6 = highest)",
                "Compare cities by class, not by value. " + (pc.get("credits") or "").strip()]
    net_note = pc.get("network_note", "Network: streets cars can use (OpenStreetMap drivable roads); "
                                      "footways, paths and steps are not included")
    if net_note:                                       # what the routes run on, said on the poster
        foot.insert(1, str(net_note).strip())
        rec["network_note"] = str(net_note).strip()
    dates = {str(c["osm_snapshot_date"]) for c in rec["cities"]}
    if len(dates) == 1:                     # one snapshot for every city: say it once
        snaps = f"snapshot {dates.pop()} for all {len(rec['cities'])} cities"
    else:
        snaps = " · ".join(f"{c['name']}: OSM {c['osm_snapshot_date']}" for c in rec["cities"])
    foot.append(("Road and water data" if subject == "bridges" else "Road data")
                + " © OpenStreetMap contributors (ODbL 1.0) · " + snaps)
    if pc.get("inspired_by"):
        foot.append(str(pc["inspired_by"]).strip())
    cite = cite_line(pc, lambda m: (print("  WARNING:", m, file=sys.stderr), rec.setdefault("warnings", []).append(m)))
    if cite:
        foot.append(cite)
        rec["cite"] = cite
    fs_foot = float(pc.get("footer_size", W * 0.42 if not vertical else 12))
    foot_col = readable(muted, bg, ink)
    fig.text(0.03, foot_y, "\n".join(foot), ha="left", va="bottom", color=foot_col, fontsize=fs_foot, linespacing=1.6)
    sig = pc.get("signature") or {}
    if sig.get("author"):
        fig.text(0.97, foot_y, f"Map: {sig['author']} · ORCID {sig.get('orcid', '')}", ha="right", va="bottom",
                 color=foot_col, fontsize=fs_foot)
    import logo as L                        # same rule as the city posters (logo.py)
    img, lpath, how = L.load(sig, bg, ink)
    print(f"  logo: {how}" + (f" ({lpath})" if lpath and img is not None else ""))
    if img is not None:
        lw = 0.05 if not vertical else 1.0 / W                   # vertical: 1 inch wide
        lh = lw * W / H * img.shape[0] / img.shape[1]
        lax = fig.add_axes([0.97 - lw, logo_y, lw, lh])
        lax.imshow(img)
        lax.axis("off")
    rec["layout"] = layout

    out = pc.get("output", {}).get("dir", "output/poster_cities")
    os.makedirs(out, exist_ok=True)
    stem = (pc.get("output", {}).get("name", "poster_cities") + ("_bridges" if subject == "bridges" else "")
            + f"_{pc.get('theme', 'light')}")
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
    ap.add_argument("--subject", default=None, choices=["streets", "bridges"],
                    help="override: streets or bridges (default: subjects/subject in the config)")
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
    subjects = [a.subject] if a.subject else (pc.get("subjects") or [pc.get("subject", "streets")])
    for s_ in subjects:
        if s_ not in ("streets", "bridges"):
            raise SystemExit(f"subject '{s_}': streets or bridges")
    for s_ in subjects:
        for t in themes:
            if t not in THEMES:
                raise SystemExit(f"theme '{t}': light or dark")
            q = dict(pc)
            q.update(pc.get("theme_overrides", {}).get(t, {}))
            q["theme"], q["subject"] = t, s_
            print(f"[poster_cities] {s_} · {t}")
            make(q, a.config)


if __name__ == "__main__":
    main()

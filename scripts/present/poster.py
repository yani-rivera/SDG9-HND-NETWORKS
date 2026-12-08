"""Static poster: streets by betweenness, buffer greyed, stats + graphs, credits, signature."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.gridspec import GridSpec

import classes
import graphs

THEMES = {
    "light": {"background": "#f3ecdd", "ink": "#2b2620", "muted": "#7a7266", "buffer": "#cfc8b8",
              "accent": "#c4622d", "glow": False},
    "dark": {"background": "#0b1020", "ink": "#e8e2d0", "muted": "#8a93a6", "buffer": "#232a3d",
             "accent": "#f2b544", "glow": True},
}


def theme(pc):
    t = dict(THEMES.get(pc.get("theme", "light"), THEMES["light"]))
    t.update({k: pc[k] for k in ("background", "ink", "muted", "buffer", "accent", "glow") if k in pc})
    return t


def _lines(gdf):
    segs = []
    for geom in gdf.geometry:
        parts = getattr(geom, "geoms", [geom])
        for p in parts:
            segs.append(np.asarray(p.coords)[:, :2])
    return segs


def make_variants(e, streets, gaps, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs):
    """One poster per theme in poster.variants (e.g. [cream, dark]); else a single poster."""
    import copy
    themes = cfg.get("themes") or {}
    variants = (cfg.get("poster") or {}).get("variants") or []
    if not variants:
        return make(e, streets, gaps, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs)
    for v in variants:
        if v not in themes:
            prov.warn(f"poster.variants: '{v}' is not in themes; skipped")
            continue
        t = themes[v]
        c2 = copy.deepcopy(cfg)
        c2["classes"]["colors"] = t["colors"]
        if t.get("widths"):
            c2["classes"]["widths"] = t["widths"]
        c2["poster"]["theme"] = t.get("theme", "light")
        for k in ("background", "ink", "muted", "buffer", "accent", "glow"):
            c2["poster"].pop(k, None)
            if k in t:
                c2["poster"][k] = t[k]
        make(e, streets, gaps, report_geom, buffer_geom, c2, out_dir, flag, prov, metric_crs, suffix=f"_{v}")


def make(e, streets, gaps, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs, suffix=""):
    pc = cfg.get("poster") or {}
    m = cfg["inputs"]["metric"]
    import matplotlib.patheffects as pe
    th = theme(pc)
    bg, INK, MUTED = th["background"], th["ink"], th["muted"]
    graphs.set_theme(INK, MUTED, th["accent"])
    em = e.to_crs(metric_crs)
    b, log = classes.breaks(em.loc[em[flag], m], cfg)
    k = classes.classify(em[m], b, log)
    cols, wid = classes.colors(cfg)

    w_in = float(pc.get("width_in", 18))
    fig = plt.figure(figsize=(w_in, w_in * 1.35), dpi=int(pc.get("dpi", 300)))
    fig.patch.set_facecolor(bg)
    gs = GridSpec(3, 2, figure=fig, height_ratios=[0.07, 0.68, 0.25], hspace=0.08, wspace=0.25,
                  left=0.05, right=0.95, top=0.97, bottom=0.05)

    head = fig.add_subplot(gs[0, :]); head.axis("off")
    head.text(0.5, 0.65, cfg["area"]["title"], ha="center", va="center", fontsize=w_in * 2.4,
              fontweight="bold", color=INK)
    head.text(0.5, 0.15, cfg["area"].get("subtitle", ""), ha="center", va="center",
              fontsize=w_in * 0.9, color=INK)

    ax = fig.add_subplot(gs[1, :])
    ax.set_facecolor(bg); ax.set_aspect("equal"); ax.axis("off")
    # buffer edges first, in grey
    buf = em[~em[flag]]
    ax.add_collection(LineCollection(_lines(buf), colors=th["buffer"], linewidths=0.2, zorder=1))
    glow_from = int(pc.get("glow_from_class", len(cols) - 3)) if th["glow"] else len(cols)
    for i in range(len(cols)):
        sub = em[em[flag] & (k == i)]
        if len(sub):
            segs = _lines(sub)
            if i >= glow_from:     # soft halo under the brightest classes
                for mult, alpha in ((6, 0.06), (3, 0.12)):
                    ax.add_collection(LineCollection(segs, colors=cols[i], linewidths=wid[i] * mult,
                                                     alpha=alpha, zorder=2 + i, capstyle="round"))
            ax.add_collection(LineCollection(segs, colors=cols[i], linewidths=wid[i],
                                             zorder=2 + i, capstyle="round"))
    for geom, ls in ((report_geom, "-"), (buffer_geom, ":")):
        for p in getattr(geom, "geoms", [geom]):
            x, y = p.exterior.xy
            ax.plot(x, y, color=MUTED, lw=0.6, ls=ls, zorder=20)
    # labels for the top corridors, placed on their longest reported piece
    import matplotlib.patheffects as pe
    from streets import street_key
    n_lab = int(pc.get("label_top_n", 8))
    if n_lab and len(streets):
        rep = em[em[flag]].copy()
        rep["street"] = street_key(rep)
        span = max(buffer_geom.bounds[2] - buffer_geom.bounds[0], 1.0)
        min_gap = span * float(pc.get("label_min_gap", 0.04))
        placed = []
        for name in streets["street"].head(n_lab * 3):
            if len(placed) >= n_lab:
                break
            sub = rep[rep["street"] == name]
            if sub.empty:
                continue
            g = sub.loc[sub["length_m"].idxmax()].geometry
            pt = g.interpolate(0.5, normalized=True)
            if any(pt.distance(q) < min_gap for q in placed):
                continue
            placed.append(pt)
            ax.text(pt.x, pt.y, name, fontsize=w_in * 0.55, color=INK, ha="center", va="center",
                    zorder=30, path_effects=[pe.withStroke(linewidth=3, foreground=bg)])
    pls = (cfg.get("places") or {}).get("items", [])
    if pls and (cfg.get("places") or {}).get("on_poster", True):
        import geopandas as gpd
        from shapely.geometry import Point
        pts = gpd.GeoSeries([Point(float(q["lon"]), float(q["lat"])) for q in pls], crs=4326).to_crs(metric_crs)
        for q, pt in zip(pls, pts):
            ax.text(pt.x, pt.y, str(q["name"]).upper(), fontsize=w_in * 0.85, color=INK, ha="center",
                    va="center", fontweight="bold", zorder=40,
                    path_effects=[pe.withStroke(linewidth=4, foreground=bg)])
    # extent: report | analysis | [lon_min, lat_min, lon_max, lat_max] (e.g. the urban area only)
    ex = pc.get("extent", "report")
    if isinstance(ex, (list, tuple)) and len(ex) == 4:
        import geopandas as gpd
        from shapely.geometry import box as _box
        ext = gpd.GeoSeries([_box(*map(float, ex))], crs=4326).to_crs(metric_crs).iloc[0]
    else:
        ext = report_geom if ex == "report" else buffer_geom
    minx, miny, maxx, maxy = ext.bounds
    pad = 0.02 * max(maxx - minx, maxy - miny)
    ax.set_xlim(minx - pad, maxx + pad); ax.set_ylim(miny - pad, maxy + pad)

    # optional inset: a closer look at the urban core
    ins = pc.get("inset")
    if ins and ins.get("bbox"):
        import geopandas as gpd
        from shapely.geometry import box as _box
        ib = gpd.GeoSeries([_box(*ins["bbox"])], crs=4326).to_crs(metric_crs).iloc[0]
        iax = ax.inset_axes(ins.get("position", [0.0, 0.62, 0.36, 0.36]))
        iax.set_facecolor(bg); iax.set_aspect("equal")
        iax.set_xticks([]); iax.set_yticks([])
        for sp in iax.spines.values():
            sp.set_color(MUTED); sp.set_linewidth(0.8)
        clip = em[em.intersects(ib)]
        kk = classes.classify(clip[m], b, log)
        for i in range(len(cols)):
            sub = clip[clip[flag].values & (kk == i)]
            if len(sub):
                iax.add_collection(LineCollection(_lines(sub), colors=cols[i], linewidths=wid[i] * 1.6,
                                                  zorder=2 + i, capstyle="round"))
        x0, y0, x1, y1 = ib.bounds
        iax.set_xlim(x0, x1); iax.set_ylim(y0, y1)
        ax.plot(*ib.exterior.xy, color=MUTED, lw=0.8, zorder=21)
        if ins.get("title"):
            iax.set_title(ins["title"], fontsize=w_in * 0.5, color=INK, loc="left")

    # legend (classes by rank of betweenness)
    labels = ["1  lowest"] + [str(i + 1) for i in range(1, len(cols) - 1)] + [f"{len(cols)}  highest"]
    for i, c in enumerate(cols):
        ax.plot([], [], color=c, lw=wid[i] * 2.5, label=labels[i])
    has_buffer = buffer_geom.difference(report_geom).area > 1.0
    ax.plot([], [], color=th["buffer"], lw=1, label=pc.get("buffer_label") or (
        "buffer (computed, not reported)" if has_buffer else "crossing the limit (computed, not reported)"))
    leg = ax.legend(loc="lower left", frameon=False, fontsize=w_in * 0.45, labelcolor=INK,
                    title="Edge betweenness (quantiles, log)", title_fontsize=w_in * 0.5)
    leg.get_title().set_color(INK)

    low = GridSpec(1, 2, figure=fig, left=0.2, right=0.95, top=0.24, bottom=0.07, wspace=0.3)
    ax1 = fig.add_subplot(low[0, 0]); ax1.set_facecolor("none")
    graphs.lollipop(ax1, streets, int(pc.get("graph_top_n", 12)))
    ax2 = fig.add_subplot(low[0, 1]); ax2.set_facecolor("none")
    graphs.histogram(ax2, e.loc[e[flag], m])

    st = prov.rec["stats"]
    stats = (f"{st.get('edges', 0):,} edges · {st.get('edges_in_report_area', 0):,} {pc.get('report_name', 'inside the boundary')} · "
             f"OSM snapshot {cfg['inputs']['osm_snapshot_date']}")
    fig.text(0.05, 0.022, stats, fontsize=w_in * 0.45, color=INK)
    fig.text(0.05, 0.01, cfg.get("credits", "").strip(), fontsize=w_in * 0.38, color=MUTED, wrap=True)
    sig = cfg.get("signature") or {}
    fig.text(0.95, 0.01, f"Map: {sig.get('author', '')} · ORCID {sig.get('orcid', '')}",
             ha="right", fontsize=w_in * 0.42, color=MUTED)
    logo = sig.get("logo")
    if logo and os.path.exists(logo):
        img = plt.imread(logo)
        lax = fig.add_axes([0.9, 0.022, 0.05, 0.03]); lax.imshow(img); lax.axis("off")

    for f in pc.get("formats", ["png", "pdf"]):
        p = os.path.join(out_dir, f"poster_{cfg['area']['id']}{suffix}.{f}")
        fig.savefig(p, facecolor=bg)
        prov.output(p)
    plt.close(fig)

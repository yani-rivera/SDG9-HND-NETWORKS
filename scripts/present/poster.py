"""Static poster: streets by betweenness, buffer greyed, stats + graphs, credits, signature."""
import os
import sys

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


def theme(pc, palette=None):
    """Theme colours. background, ink, muted, buffer and accent may be a colour or a colour spec
    (see resolve_color): e.g. background: {from: "palette:1", darker: 0.6}. palette = the theme's
    class colours, needed for palette:N."""
    name = pc.get("theme", "light")
    t = dict(THEMES.get(name, THEMES["light"]))
    t.update({k: pc[k] for k in ("background", "ink", "muted", "buffer", "accent", "glow") if k in pc})
    light = name != "dark"
    t["background"] = resolve_color(t["background"], None, None, None, palette, light, "background")
    for k in ("ink", "muted", "buffer", "accent"):
        t[k] = resolve_color(t[k], None, None, t["background"], palette, light, k)
    return t


def fade_low(cols, bg, fade):
    """Blend the lower classes toward the background (lowest = fade share of background,
    highest = its own colour), as in the circle posters. The palette itself stays as configured."""
    from matplotlib.colors import to_hex, to_rgb
    n = len(cols)
    if not fade or n < 2:
        return list(cols)
    b = np.array(to_rgb(bg))
    out = []
    for i, c in enumerate(cols):
        t = float(fade) * (1 - i / (n - 1))
        out.append(to_hex(b * t + np.array(to_rgb(c)) * (1 - t)))
    return out


HOW_TO_READ = ("This map highlights each street by how many of the shortest routes across the city "
               "would pass along it. The strongest lines are the corridors. Routes are measured by "
               "distance, not travel time or traffic.")


def _round_map(ax, ext, pc, cfg, metric_crs, bg, muted, pts=None):
    """Clip everything drawn so far to a circle. Centre: map_center = streets (median of the
    reported streets; default), places (first entry of places.items, the city centre), extent
    (centre of the frame) or [lon, lat]. Radius: map_radius_km, else it fits the streets
    (map_fit_quantile of their distances to the centre, default 0.98), else half the frame."""
    import geopandas as gpd
    from shapely.geometry import Point
    pls = (cfg.get("places") or {}).get("items") or []
    c = pc.get("map_center", "streets")
    if c == "streets" and pts is not None and len(pts):
        from shapely.geometry import Point as _P
        ctr = _P(float(np.median(pts[:, 0])), float(np.median(pts[:, 1])))
    elif isinstance(c, (list, tuple)) and len(c) == 2:
        ctr = gpd.GeoSeries([Point(float(c[0]), float(c[1]))], crs=4326).to_crs(metric_crs).iloc[0]
    elif c == "places" and pls:
        ctr = gpd.GeoSeries([Point(float(pls[0]["lon"]), float(pls[0]["lat"]))], crs=4326).to_crs(metric_crs).iloc[0]
    else:
        ctr = ext.centroid
    x0, y0, x1, y1 = ext.bounds
    if pc.get("map_radius_km"):
        r = float(pc["map_radius_km"]) * 1000
    elif pts is not None and len(pts):
        d = np.hypot(pts[:, 0] - ctr.x, pts[:, 1] - ctr.y)
        r = float(np.quantile(d, float(pc.get("map_fit_quantile", 0.98)))) * 1.03
    else:
        r = min(x1 - x0, y1 - y0) / 2
    circ = plt.Circle((ctr.x, ctr.y), r, transform=ax.transData, facecolor="none", edgecolor="none")
    ax.add_patch(circ)
    for art in list(ax.collections) + list(ax.lines):
        art.set_clip_path(circ)
    ax.add_patch(plt.Circle((ctr.x, ctr.y), r, fill=False, edgecolor=muted, lw=0.6,
                            alpha=float(pc.get("ring_alpha", 0.5)), zorder=25))
    pad = r * 0.02
    ax.set_xlim(ctr.x - r - pad, ctr.x + r + pad); ax.set_ylim(ctr.y - r - pad, ctr.y + r + pad)
    return (ctr.x, ctr.y, r)


def _contrast(a, b):
    """WCAG contrast ratio between two colours (1 to 21)."""
    from matplotlib.colors import to_rgb

    def lum(c):
        rgb = np.array(to_rgb(c))
        lin = np.where(rgb <= 0.03928, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _labels(ax, fig, em, flag, streets, cfg, pc, metric_crs, w_in, ink, bg, circle, num_color=None,
            num_styles=None):
    """num_styles: optional {rank: "filled" | "ring" | "soft"} for the number circles (bridge map)."""
    import geopandas as gpd
    import matplotlib.patheffects as pe
    from shapely.geometry import Point
    from streets import street_key
    ax.apply_aspect()                          # final axes box before measuring text
    rend = fig.canvas.get_renderer()
    taken = []
    place_boxes = []                           # place names: never covered, not even by a forced number
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()

    def inside(x, y):
        if circle is not None:
            return (x - circle[0]) ** 2 + (y - circle[1]) ** 2 <= (circle[2] * 0.95) ** 2
        return x0 <= x <= x1 and y0 <= y <= y1

    def put(x, y, text, force=False, tight=False, avoid_places=False, **kw):
        """force: ignore other labels; tight: let circles touch (no margin); avoid_places:
        with force, still refuse a spot under a place name."""
        if not inside(x, y):
            return False
        t = ax.text(x, y, text, ha="center", va="center", **kw)
        halo = float(pc.get("label_number_halo", 4))
        if kw.get("bbox"):                     # numbers: measure the whole circle, not just the digits
            if halo:                           # buffer: a ring of background colour around the circle
                t.get_bbox_patch().set_path_effects([pe.withStroke(linewidth=halo, foreground=bg)])
            t.update_bbox_position_size(rend)
            bb = t.get_bbox_patch().get_window_extent(rend)
            grow = 1 + (halo * fig.dpi / 72) / max(bb.width, 1)     # + the buffer
            bb_n = bb.expanded(grow * 1.1, grow * 1.1)               # normal margin
            bb = bb.expanded(grow, grow) if tight else bb_n          # tight: circles may touch
        else:
            bb = bb_n = t.get_window_extent(rend).expanded(1.08, 1.3)
        others = [o for o in taken if not any(o is q for q in place_boxes)]
        if (not force and (any(bb.overlaps(o) for o in others)
                           or any(bb_n.overlaps(o) for o in place_boxes))) or \
                (avoid_places and any(bb_n.overlaps(o) for o in place_boxes)):
            t.remove()
            return False
        taken.append(bb)
        return True

    def put_leader(pt, text, color, kw):
        """Number beside its street: rings of spots around the street point (in screen
        pixels), the first free one wins, with a thin line back to the street."""
        bx, by = ax.transData.transform((pt.x, pt.y))
        step = kw["fontsize"] * fig.dpi / 72 * 2.2               # about one circle across
        inv = ax.transData.inverted()
        for ring in (1.6, 2.4, 3.2, 4.2):
            for a in np.linspace(0, 2 * np.pi, 16, endpoint=False):
                x, y = inv.transform((bx + ring * step * np.cos(a), by + ring * step * np.sin(a)))
                if put(x, y, text, **kw):
                    ax.plot([pt.x, x], [pt.y, y], color=color, lw=0.7, zorder=29,
                            solid_capstyle="round")
                    ax.plot([pt.x], [pt.y], marker="o", ms=2.2, color=color, zorder=29)
                    return True
        return False

    plc = cfg.get("places") or {}
    pls = plc.get("items", [])
    if pls and plc.get("on_poster", True):
        pts = gpd.GeoSeries([Point(float(q["lon"]), float(q["lat"])) for q in pls], crs=4326).to_crs(metric_crs)
        for q, pt in zip(pls, pts):
            # optional offset: the name moves away from the town (km east, km north); a dot marks the
            # town and a thin line joins them, so the name no longer covers what is at the centre
            dx, dy = (q.get("label_offset_km") or plc.get("label_offset_km") or [0, 0])
            lx, ly = pt.x + float(dx) * 1000, pt.y + float(dy) * 1000
            moved = bool(dx or dy)
            halo = [pe.withStroke(linewidth=4, foreground=bg)]
            if put(lx, ly, str(q["name"]).upper(), fontsize=w_in * 0.85, color=ink, fontweight="bold",
                   zorder=40, path_effects=halo):
                place_boxes.append(taken[-1])
                if moved:
                    ax.plot([pt.x, lx], [pt.y, ly], color=ink, lw=0.8, alpha=0.8, zorder=39,
                            solid_capstyle="round", path_effects=[pe.withStroke(linewidth=2.2, foreground=bg)])
                    ax.plot([pt.x], [pt.y], marker="o", ms=4, color=ink, mec=bg, mew=1.0, zorder=41)
            elif moved:
                print(f"  WARNING: place '{q['name']}': label_offset_km {dx}, {dy} puts the name outside the "
                      f"map or on another label; not drawn", file=sys.stderr)
    n_lab = int(pc.get("label_top_n", 8))
    numbers = pc.get("label_style", "names") == "numbers"
    listed = []                                # (rank, name) for the side list
    if n_lab and len(streets):
        rep = em[em[flag]].copy()
        rep["street"] = street_key(rep)
        done = 0
        pool = n_lab * 4
        if numbers and not pc.get("label_list_pos"):   # numbers refer to the Top corridors chart
            pool = int(pc.get("graph_top_n", 12))
        for rank, name in enumerate(streets["street"].head(pool), start=1):
            if done >= n_lab:
                break
            sub = rep[rep["street"] == name]
            if sub.empty:
                if numbers:
                    print(f"  WARNING: label {rank} '{name}': no reported piece found; no number on the map",
                          file=sys.stderr)
                continue
            fr = (0.5, 0.3, 0.7, 0.15, 0.85) if numbers else (0.5, 0.3, 0.7)
            n_pc = 40 if numbers else 8            # numbers: try (almost) every piece of the street
            tries = [row.geometry.interpolate(f, normalized=True)
                     for _, row in sub.sort_values("length_m", ascending=False).head(n_pc).iterrows()
                     for f in fr]
            nc = num_color or ink              # palette: the top class colour (the corridors' colour)
            sty = (num_styles or {}).get(rank, "ring")
            from matplotlib.colors import to_hex as _hx, to_rgb as _rgb
            # filled: solid disc, background digits; ring: full-colour ring and digits; soft: a solid
            # disc in the softer colour (as the "other" dots) with whichever of ink/background reads best
            st_ = float(pc.get("label_soft_strength", 0.7))
            soft = _hx(np.array(_rgb(bg)) * (1 - st_) + np.array(_rgb(nc)) * st_)
            soft_txt = max((bg, ink), key=lambda c: _contrast(c, soft))
            fc_, tc_, ec_ = {"filled": (nc, bg, nc), "soft": (soft, soft_txt, soft)}.get(sty, (bg, nc, nc))
            num_kw = dict(fontsize=w_in * 0.45 * float(pc.get("label_number_scale", 1.25)), color=tc_,
                          fontweight="bold", zorder=30,
                          bbox=dict(boxstyle="circle,pad=0.3", fc=fc_, ec=ec_, lw=0.8 if sty != "ring" else 1.2))
            if numbers:                        # every chart street gets its number, in steps:
                inside_ = [t for t in tries if inside(t.x, t.y)]
                if inside_ and taken:          # forced spots ordered free-est first
                    disp = ax.transData.transform([(t.x, t.y) for t in inside_])
                    cen = np.array([[(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2] for o in taken])
                    order = np.argsort([-np.min(np.hypot(*(cen - d).T)) for d in disp])
                    inside_ = [inside_[i] for i in order]
                plan = ([(t, {}) for t in tries]                                   # 1. free spot
                        + [(t, {"tight": True}) for t in tries]                    # 2. circles may touch
                        + [(t, {"leader": True}) for t in inside_[:6]]             # 3. beside it, with a leader line
                        + [(t, {"force": True, "avoid_places": True}) for t in inside_]  # 4. never under a name
                        + [(t, {"force": True}) for t in inside_[:1]])             # 5. last resort
            else:
                plan = [(t, {}) for t in tries]
            for pt, opts in plan:
                if numbers and opts.get("leader"):
                    ok = put_leader(pt, str(rank), nc, num_kw)
                elif numbers:                  # rank = same order as the "Top corridors" chart
                    ok = put(pt.x, pt.y, str(rank), **opts, **num_kw)
                else:
                    ok = put(pt.x, pt.y, name, fontsize=w_in * 0.55, color=ink, zorder=30,
                             path_effects=[pe.withStroke(linewidth=3, foreground=bg)])
                if ok:
                    done += 1
                    listed.append((rank, name))
                    break
            else:
                if numbers:
                    print(f"  WARNING: label {rank} '{name}': no piece inside the map; no number on the map",
                          file=sys.stderr)
    if numbers and listed and pc.get("label_list_pos"):   # optional key beside the map (axes fraction)
        lx, ly = pc["label_list_pos"]
        ax.text(lx, ly, pc.get("label_list_title", "Main corridors"), transform=ax.transAxes,
                ha="left", va="top", fontsize=w_in * 0.55, color=ink, fontweight="bold")
        ax.text(lx, ly - 0.03, "\n".join(f"{r:>2}  {n}" for r, n in listed), transform=ax.transAxes,
                ha="left", va="top", fontsize=w_in * 0.5, color=ink, linespacing=1.6)
    return {r for r, _ in listed}              # ranks that got a number on the map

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
        c2 = variant_cfg(cfg, v, prov)
        if c2 is not None:
            make(e, streets, gaps, report_geom, buffer_geom, c2, out_dir, flag, prov, metric_crs, suffix=f"_{v}")


# --- text styles (title, subtitle, how to read, stats, credits, signature) ------------------------
# poster.text.<part> in the config: size (pt) or scale (x poster width in inches), color, weight, style.
# color: ink | muted | palette:N | "#rrggbb" | {from: <colour>, lighter|darker: 0..1} | {light, dark}. Missing keys keep
# the defaults below, which are the look before release 1.3.0. bridges.text.<part> overrides it on the bridge map.
TEXT_DEFAULTS = {
    "title":       {"scale": 2.4,  "color": "ink",   "weight": "bold"},
    "subtitle":    {"scale": 0.9,  "color": "ink"},
    "how_to_read": {"scale": 0.62, "color": "muted", "style": "italic"},
    "stats":       {"scale": 0.45, "color": "ink"},
    "credits":     {"scale": 0.38, "color": "muted"},
    "signature":   {"scale": 0.42, "color": "muted"},
}


def resolve_color(*a, **k):
    """Moved to palette.py (all colour logic lives there); kept here so older calls still work."""
    import palette
    return palette.resolve_color(*a, **k)


def text_kw(pc, part, w_in, ink, muted, bg, over=None, palette=None):
    """Matplotlib text keywords for one part of the poster text (see TEXT_DEFAULTS)."""
    st = dict(TEXT_DEFAULTS[part])
    for src in ((pc or {}).get("text") or {}, (over or {}).get("text") or {}):
        st.update({k: v for k, v in (src.get(part) or {}).items() if v is not None})
    size = float(st["size"]) if st.get("size") is not None else w_in * float(st["scale"])
    kw = {"fontsize": size, "color": resolve_color(st.get("color", "ink"), ink, muted, bg, palette,
                                                   what=f"text.{part}.color")}
    if st.get("weight"):
        kw["fontweight"] = st["weight"]
    if st.get("style"):
        kw["style"] = st["style"]
    return kw


def footer(fig, cfg, w_in, ink, muted, bg, stats, over=None, palette=None):
    """Stats line, credits, signature and logo (the same on every poster of the series)."""
    from matplotlib.colors import to_rgb
    import textwrap
    pc = cfg.get("poster") or {}
    k_cred = text_kw(pc, "credits", w_in, ink, muted, bg, over, palette)
    k_stats = text_kw(pc, "stats", w_in, ink, muted, bg, over, palette)
    k_sig = text_kw(pc, "signature", w_in, ink, muted, bg, over, palette)
    fs = k_cred["fontsize"]                            # credits font size (pt)
    fig_h_pt = fig.get_figheight() * 72
    # wrap the credits so they stop before the signature (about 62 % of the width)
    width_chars = max(40, int(0.62 * w_in * 72 / (0.55 * fs)))
    cred = textwrap.fill(" ".join(cfg.get("credits", "").split()), width=width_chars)
    n_lines = cred.count("\n") + 1
    fig.text(0.05, 0.01, cred, va="bottom", linespacing=1.35, **k_cred)
    stats_y = 0.01 + (n_lines * fs * 1.35 + fs * 0.9) / fig_h_pt    # the stats line sits above the credits
    fig.text(0.05, max(0.022, stats_y), stats, va="bottom", **k_stats)
    sig = cfg.get("signature") or {}
    fig.text(0.95, 0.01, f"Map: {sig.get('author', '')} · ORCID {sig.get('orcid', '')}",
             ha="right", **k_sig)
    import logo as L                           # logo file + tint for the background (logo.py)
    img, lpath, how = L.load(sig, bg, ink)
    if img is None and lpath:
        print(f"      logo: {how}")
    if img is not None:
        lax = fig.add_axes([0.9, 0.022, 0.05, 0.03]); lax.imshow(img); lax.axis("off")


def variant_cfg(cfg, v, prov):
    """A copy of cfg with theme v applied (palette, widths, poster colours); None if v is unknown."""
    import copy
    themes = cfg.get("themes") or {}
    if v not in themes:
        prov.warn(f"poster.variants: '{v}' is not in themes; skipped")
        return None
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
    return c2


SEA_DEFAULT = {"light": "#dfe4e2", "dark": "#0e1622"}   # same as the cities poster and the viewer


def _sea(ax, cfg, pc, prov, metric_crs, buffer_geom, bg):
    """Water areas under the streets. Source: poster.sea (path, kind: area, origin) or, by
    default, the kind: area entries of bridges.water, so poster, bridge map and viewer match.
    Colour: poster.sea_color, else the light / dark default by background."""
    srcs = pc.get("sea")
    if srcs is False:
        return
    if srcs is None:
        srcs = [w for w in ((cfg.get("bridges") or {}).get("water") or []) if w.get("kind") == "area"]
    elif isinstance(srcs, dict):
        srcs = [srcs]
    if not srcs:
        return
    import geopandas as gpd
    import bridges as _b
    from matplotlib.colors import to_rgb

    from viewer import _QuietProv               # load_water records into prov; keep warnings only
    region = gpd.GeoSeries([buffer_geom.buffer(30000)], crs=metric_crs).to_crs(4326).total_bounds
    areas = [g for _, g in _b.load_water(srcs, tuple(region), metric_crs, _QuietProv(prov))]
    if not areas:
        return
    col = pc.get("sea_color") or SEA_DEFAULT["dark" if sum(to_rgb(bg)) / 3 < 0.5 else "light"]
    for g in areas:
        g.plot(ax=ax, color=col, linewidth=0, zorder=0)
    for i, src in enumerate(srcs):
        if src.get("path") and os.path.exists(src["path"]):
            prov.input(f"poster_sea_{i}", src["path"])


def make(e, streets, gaps, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs, suffix=""):
    pc = cfg.get("poster") or {}
    m = cfg["inputs"]["metric"]
    import matplotlib.patheffects as pe
    cols, wid = classes.colors(cfg)
    th = theme(pc, cols)
    bg, INK, MUTED = th["background"], th["ink"], th["muted"]
    em = e.to_crs(metric_crs)
    b, log = classes.breaks(em.loc[em[flag], m], cfg)
    k = classes.classify(em[m], b, log)
    chart_cols = list(cols)                    # charts: the palette as configured (readable bars)
    # style: lines (default) = crisp lines as in the circle posters: no halo, lower classes
    # faded toward the background, one line scale; glow = the old look with halos on dark themes
    style = pc.get("style", "lines")
    if style == "lines":
        cols = fade_low(cols, bg, pc.get("fade", 0.55))
        wid = [w * float(pc.get("line_scale", 1.0)) for w in wid]
        th["glow"] = False
    graphs.set_theme(INK, MUTED, th["accent"], classes=chart_cols, breaks=classes.log_breaks(b, log))

    w_in = float(pc.get("width_in", 18))
    fig = plt.figure(figsize=(w_in, w_in * 1.35), dpi=int(pc.get("dpi", 300)))
    fig.patch.set_facecolor(bg)
    gs = GridSpec(3, 2, figure=fig, height_ratios=[0.07, 0.68, 0.25], hspace=0.08, wspace=0.25,
                  left=0.05, right=0.95, top=float(pc.get("top", 0.97)), bottom=0.05)

    head = fig.add_subplot(gs[0, :]); head.axis("off")
    head.text(0.5, float(pc.get("title_y", 0.65)), cfg["area"]["title"], ha="center", va="center",
              **text_kw(pc, "title", w_in, INK, MUTED, bg, palette=chart_cols))
    head.text(0.5, 0.15, cfg["area"].get("subtitle", ""), ha="center", va="center",
              **text_kw(pc, "subtitle", w_in, INK, MUTED, bg, palette=chart_cols))
    htr = pc.get("how_to_read", HOW_TO_READ)    # one line for readers: what the colours mean
    if htr:
        head.text(0.5, float(pc.get("how_to_read_y", -0.12)), str(htr).strip(), ha="center", va="center",
                  **text_kw(pc, "how_to_read", w_in, INK, MUTED, bg, palette=chart_cols))

    ax = fig.add_subplot(gs[1, :])
    ax.set_facecolor(bg); ax.set_aspect("equal"); ax.axis("off")
    _sea(ax, cfg, pc, prov, metric_crs, buffer_geom, bg)     # coastal cities: sea under everything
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
    for geom, ls in (((report_geom, "-"), (buffer_geom, ":")) if pc.get("show_boundary", True) else ()):
        for p in getattr(geom, "geoms", [geom]):
            x, y = p.exterior.xy
            ax.plot(x, y, color=MUTED, lw=0.6, ls=ls, zorder=20)
    # extent: report | analysis | network | [lon_min, lat_min, lon_max, lat_max]
    # network = the streets reported inside the boundary (drops the empty rural part of a big municipality)
    ex = pc.get("extent", "report")
    if ex == "network":
        from shapely.geometry import box as _box
        rep_e = em[em[flag]]
        lo = float(pc.get("network_trim", 0.0))      # e.g. 0.005: ignore the outermost 0.5 % of streets
        if lo > 0:
            c = rep_e.geometry.centroid
            xs, ys = c.x.values, c.y.values
            ext = _box(np.quantile(xs, lo), np.quantile(ys, lo), np.quantile(xs, 1 - lo), np.quantile(ys, 1 - lo))
        else:
            ext = _box(*rep_e.total_bounds)
    elif isinstance(ex, (list, tuple)) and len(ex) == 4:
        import geopandas as gpd
        from shapely.geometry import box as _box
        ext = gpd.GeoSeries([_box(*map(float, ex))], crs=4326).to_crs(metric_crs).iloc[0]
    else:
        ext = report_geom if ex == "report" else buffer_geom
    minx, miny, maxx, maxy = ext.bounds
    pad = 0.02 * max(maxx - minx, maxy - miny)
    ax.set_xlim(minx - pad, maxx + pad); ax.set_ylim(miny - pad, maxy + pad)

    # map_shape: round = clip the whole map to a circle (as the city circle posters)
    circle = None
    if pc.get("map_shape", "box") == "round":
        mids = em[em[flag]].geometry.interpolate(0.5, normalized=True)
        circle = _round_map(ax, ext, pc, cfg, metric_crs, bg, MUTED,
                            pts=np.column_stack([mids.x.values, mids.y.values]))
        prov.stat(f"poster_circle{suffix}", {"radius_km": round(circle[2] / 1000, 2),
                                             "fixed": bool(pc.get("map_radius_km"))})

    # labels last (after the extent), places first, then corridor names; a label that would
    # overlap one already placed, or fall outside the circle, is skipped
    on_map = _labels(ax, fig, em, flag, streets, cfg, pc, metric_crs, w_in, INK, bg, circle, num_color=cols[-1])

    # optional inset: a closer look at the urban core
    ins = pc.get("inset")
    if ins and ins.get("bbox"):
        import geopandas as gpd
        from shapely.geometry import box as _box
        ib = gpd.GeoSeries([_box(*ins["bbox"])], crs=4326).to_crs(metric_crs).iloc[0]
        round_ = ins.get("shape", "round") == "round"
        if round_:                             # circle inscribed in the bbox (or radius_km)
            cx0, cy0 = ib.centroid.x, ib.centroid.y
            bx0, by0, bx1, by1 = ib.bounds
            rr = float(ins["radius_km"]) * 1000 if ins.get("radius_km") else min(bx1 - bx0, by1 - by0) / 2
            ib = gpd.GeoSeries.from_xy([cx0], [cy0]).buffer(rr, 256).iloc[0]
        iax = ax.inset_axes(ins.get("position", [0.0, 0.62, 0.36, 0.36]))
        iax.set_facecolor("none" if round_ else bg); iax.set_aspect("equal")
        iax.set_xticks([]); iax.set_yticks([])
        for sp in iax.spines.values():
            if round_:
                sp.set_visible(False)
            else:
                sp.set_color(MUTED); sp.set_linewidth(0.8)
        circ = None
        if round_:
            circ = plt.Circle((cx0, cy0), rr, transform=iax.transData, facecolor=bg, edgecolor="none", zorder=1)
            iax.add_patch(circ)
        clip = em[em.intersects(ib)]
        kk = classes.classify(clip[m], b, log)
        for i in range(len(cols)):
            sub = clip[clip[flag].values & (kk == i)]
            if len(sub):
                lc = LineCollection(_lines(sub), colors=cols[i],
                                    linewidths=wid[i] * float(ins.get("line_scale", 1.0)),
                                    zorder=2 + i, capstyle="round")
                iax.add_collection(lc)
                if circ is not None:
                    lc.set_clip_path(circ)     # lines end exactly at the circle
        x0, y0, x1, y1 = ib.bounds
        iax.set_xlim(x0, x1); iax.set_ylim(y0, y1)
        if round_:
            iax.add_patch(plt.Circle((cx0, cy0), rr, fill=False, edgecolor=MUTED, lw=0.8, zorder=20))
        ax.plot(*ib.exterior.xy, color=MUTED, lw=0.8, zorder=21)
        if ins.get("title"):
            iax.set_title(ins["title"], fontsize=w_in * 0.5, color=INK, loc="center" if round_ else "left")

    # legend (classes by rank of betweenness)
    labels = ["1  lowest"] + [str(i + 1) for i in range(1, len(cols) - 1)] + [f"{len(cols)}  highest"]
    ls = float(pc.get("legend_scale", 1.4))     # legend text and swatches (was 1.0)
    for i, c in enumerate(cols):
        ax.plot([], [], color=c, lw=max(wid[i] * 2.5, 1.2) * ls, label=labels[i])
    has_buffer = buffer_geom.difference(report_geom).area > 1.0
    ax.plot([], [], color=th["buffer"], lw=1, label=pc.get("buffer_label") or (
        "buffer (computed, not reported)" if has_buffer else "crossing the limit (computed, not reported)"))
    q_title = ("Edge betweenness (classes, log)" if (cfg.get("classes") or {}).get("quantiles")
               else "Edge betweenness (quantiles, log)")
    leg_kw = {"bbox_to_anchor": tuple(pc["legend_anchor"])} if pc.get("legend_anchor") else {}
    leg = ax.legend(loc=pc.get("legend_loc", "lower left"), frameon=False, **leg_kw, fontsize=w_in * 0.45 * ls, labelcolor=INK,
                    title=q_title, title_fontsize=w_in * 0.5 * ls, handlelength=2.6)
    leg.get_title().set_color(INK)

    low = GridSpec(1, 2, figure=fig, left=0.2, right=0.95, top=0.24, bottom=0.07, wspace=0.3)
    ax1 = fig.add_subplot(low[0, 0]); ax1.set_facecolor("none")
    graphs.lollipop(ax1, streets, int(pc.get("graph_top_n", 12)),
                    numbered=pc.get("label_style", "names") == "numbers", on_map=on_map)
    ax2 = fig.add_subplot(low[0, 1]); ax2.set_facecolor("none")
    graphs.histogram(ax2, e.loc[e[flag], m], note=pc.get("spike_note", graphs.SPIKE_NOTE))

    st = prov.rec["stats"]
    stats = (f"{st.get('edges', 0):,} edges · {st.get('edges_in_report_area', 0):,} {pc.get('report_name', 'inside the boundary')} · "
             f"OSM snapshot {cfg['inputs']['osm_snapshot_date']}")
    footer(fig, cfg, w_in, INK, MUTED, bg, stats, palette=chart_cols)

    for f in pc.get("formats", ["png", "pdf"]):
        p = os.path.join(out_dir, f"poster_{cfg['area']['id']}{suffix}.{f}")
        fig.savefig(p, facecolor=bg)
        prov.output(p)
    plt.close(fig)

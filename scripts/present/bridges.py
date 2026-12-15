"""Bridge map: every bridge on top of a faint street network, drawn by how many of the shortest
routes across the city would cross it; the busiest are numbered and named in a chart.

Same frame as the city poster (round map, places, numbers, footer, signature) and the same
themes (poster.variants). Water comes from local files whose origin must be declared.

Outputs per run: bridges_map_<ID>_<variant>.png/pdf and bridge_groups_<ID>.csv (utf-8-sig,
one row per physical bridge, ranked).
"""
import os

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection
from matplotlib.colors import to_hex, to_rgb
from matplotlib.gridspec import GridSpec
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import bridge_names
import classes
import graphs
import poster
from streets import street_key

HOW_TO_READ = ("Every bridge in the street network, drawn by how many of the shortest routes across the "
               "city would cross it. The numbered ones carry the most. Routes are measured by distance, "
               "not travel time or traffic.")
TRUE = ("1", "t", "true", "yes")
# shown under the summary; bridges.definition_note in the config overrides it (one line per line)
DEFINITION_NOTE = ("A bridge is one or more OpenStreetMap pieces tagged bridge=yes that\n"
                   "touch and share a name. Only bridges on the analysed street network\n"
                   "are counted; small culverts are included when mapped as bridges.")


def is_bridge(e):
    if "bridge" not in e.columns:
        return pd.Series(False, index=e.index)
    return e["bridge"].astype(str).str.strip().str.lower().isin(TRUE)


def mix(a, b, t):
    """Colour t of the way from a to b."""
    a, b = np.array(to_rgb(a)), np.array(to_rgb(b))
    return to_hex(a * (1 - t) + b * t)


def luminance(c):
    """WCAG relative luminance of a colour (0 = black, 1 = white)."""
    rgb = np.array(to_rgb(c))
    lin = np.where(rgb <= 0.03928, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def contrast(a, b):
    """WCAG contrast ratio between two colours (1 to 21)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _hue_gap(a, b):
    """Angle between two hues in degrees (0..180); grey colours count as far from everything."""
    import colorsys
    ha, _, sa = colorsys.rgb_to_hls(*to_rgb(a))
    hb, _, sb = colorsys.rgb_to_hls(*to_rgb(b))
    if sa < 0.12 or sb < 0.12:
        return 180.0
    d = abs(ha - hb) * 360.0
    return min(d, 360.0 - d)


def strong_color(cols, bg, ink, bc, water=None):
    """The bridge colour, taken from the palette.
    1. bridges.bridge_color in the config wins when set.
    2. Otherwise walk the palette from the top colour down and take the first one that is
       readable on the background (bridges.min_contrast, default 3:1, the usual minimum for map
       symbols) and is still a colour: not near-black, near-white or grey. On a light background
       this lands on the dark side of the palette, on a dark background on the light side.
       It must also differ from the water colour (hue at least bridges.water_hue_gap_deg apart,
       default 45), or the bridges disappear into the rivers they cross.
    3. Only if no palette colour qualifies: the most colourful one that is not water-coloured
       (if every one is, the hue opposite the water: a warm colour against blue rivers), its
       lightness moved until it is readable (saturation at least bridges.min_saturation, 0.45)."""
    import colorsys
    fixed = bc.get("bridge_color", "auto")
    if fixed and str(fixed).lower() != "auto":
        return to_hex(fixed)
    target = float(bc.get("min_contrast", 3.0))
    l_min, l_max = map(float, bc.get("lightness_range", [0.18, 0.85]))

    def hls(c):
        return colorsys.rgb_to_hls(*to_rgb(c))

    def is_colour(c):
        _, l_, s_ = hls(c)
        return s_ >= 0.2 and l_min <= l_ <= l_max

    gap = float(bc.get("water_hue_gap_deg", 45))

    def not_water(c):
        return water is None or _hue_gap(c, water) >= gap

    down = [to_hex(c) for c in reversed(list(cols))]          # top colour first
    for c in down:
        if contrast(c, bg) >= target and is_colour(c) and not_water(c):
            return c
    pool = [c for c in down if not_water(c)]
    if pool:
        h, l, s = hls(max(pool, key=lambda c: hls(c)[2]))     # the most colourful non-water colour
    else:                                                      # whole palette is water-coloured:
        hw, lw_, _ = hls(water)                                # take the opposite hue
        h, l, s = (hw + 0.5) % 1.0, lw_, 0.7
    s = max(s, float(bc.get("min_saturation", 0.45)))
    darker = luminance(bg) >= 0.5
    for l2 in (np.linspace(l, l_min, 61) if darker else np.linspace(l, l_max, 61)):
        c = to_hex(colorsys.hls_to_rgb(h, l2, s))
        if contrast(c, bg) >= target:
            return c
    return to_hex(ink)


# --- one row per physical bridge ------------------------------------------------------------

def group_bridges(e, cfg, flag, metric_crs, merge_m=30.0, prov=None):
    """OSM bridge pieces inside the report area, joined into one bridge when they touch
    (within merge_m metres) and carry the same name or ref (or both have none).
    Each bridge is then named by bridge_names (corrections CSV, bridge:name, 'Puente ...' names,
    else 'Bridge on <street>'). Returns (pieces with bridge_id, ranked table)."""
    m = cfg["inputs"]["metric"]
    b = e[is_bridge(e) & e[flag]].to_crs(metric_crs).copy()
    if b.empty:
        return b, pd.DataFrame()
    b["key"] = street_key(b)
    b["bridge_id"] = -1
    nxt = 0
    for _, sub in b.groupby("key", sort=False):
        parts = sub.geometry.buffer(merge_m).union_all()
        parts = list(getattr(parts, "geoms", [parts]))
        for idx, g in zip(sub.index, sub.geometry):
            for j, p in enumerate(parts):
                if p.intersects(g):
                    b.at[idx, "bridge_id"] = nxt + j
                    break
        nxt += len(parts)
    b["w"] = b[m] * b["length_m"]
    agg = b.groupby("bridge_id").agg(
        key=("key", "first"), length_m=("length_m", "sum"), w=("w", "sum"), btw_max=(m, "max"),
        pieces=(m, "size"),
        osm_ids=("osm_id", lambda x: ";".join(sorted({str(v) for v in x.dropna()}))) if "osm_id" in b
        else (m, "size"),
        zone=("zone", "first") if "zone" in b else (m, "size"),
    ).reset_index()
    agg["btw_length_weighted"] = agg["w"] / agg["length_m"].clip(lower=1e-9)
    agg = agg.sort_values("btw_length_weighted", ascending=False).reset_index(drop=True)
    agg["rank"] = np.arange(1, len(agg) + 1)
    # the bridge's own name (bridge_names), not the street over it; repeats get the zone or a number
    agg = bridge_names.label_groups(b, agg, (cfg.get("bridges") or {}).get("names"), prov)
    b, agg = unique_labels(b, agg)
    c = b.dissolve(by="bridge_id").geometry.centroid.to_crs(4326)
    agg["lon"] = agg["bridge_id"].map(c.x).round(6)
    agg["lat"] = agg["bridge_id"].map(c.y).round(6)
    return b, agg


def unique_labels(b, agg):
    """One label per bridge from name_resolved; repeats get the zone (where there are several) or #n."""
    lab = agg["name_resolved"].astype(str).reset_index(drop=True)
    dup = lab.duplicated(keep=False)
    if "zone" in b and b["zone"].nunique() > 1:   # zone only helps where there are several (SPS metro)
        z = agg["zone"].astype(str).reset_index(drop=True)
        lab = pd.Series(np.where(dup & (z != "outside zones"), lab + " (" + z + ")", lab))
    seen = {}
    out = []
    for s_ in lab:
        seen[s_] = seen.get(s_, 0) + 1
        out.append(s_ if seen[s_] == 1 else f"{s_} #{seen[s_]}")
    agg = agg.copy()
    agg["street"] = out                       # 'street' so the shared chart and numbering read it
    b = b.copy()
    b["street_label"] = b["bridge_id"].map(dict(zip(agg["bridge_id"], agg["street"])))
    return b, agg


def crossings_and_names(pieces, table, e, water, cfg, metric_crs, prov=None):
    """What each bridge crosses, then descriptive labels for bridges with no name of their own
    (bridge_names): the street from the approaches, then 'street sobre water' or 'street sobre
    street', then unique labels again, then the review table. Shared by the bridge map and the
    viewer, so both show the same names."""
    bc = cfg.get("bridges") or {}
    names_cfg = bc.get("names")
    tol = float(bc.get("water_tol_m", 150))
    em = e.to_crs(metric_crs)
    table = classify_crossings(pieces, table, em, water, tol)
    roads = em[~is_bridge(em)].copy()                  # the network's non-bridge edges
    roads["key"] = street_key(roads)
    table = bridge_names.approach_streets(pieces, table, roads, names_cfg, prov=prov)
    table = bridge_names.water_names(pieces, table, water, names_cfg, tol, prov)
    table = bridge_names.road_names(pieces, table, roads, names_cfg, prov)
    pieces, table = unique_labels(pieces, table)
    review = (names_cfg or {}).get("review")
    if review:
        bridge_names.write_review(pieces, table, review, city_field="zone", prov=prov)
    return pieces, table


# --- what each bridge crosses -------------------------------------------------------------------

def classify_crossings(pieces, table, em, water, tol_m=150.0):
    """crosses = water | road | other, per physical bridge.
    water: a piece lies within tol_m of a water feature (HydroRIVERS lines are coarse, ~500 m
    cells, so the tolerance is generous; with OSM water a smaller one fits). road: a street that is
    not a bridge crosses under a piece (an overpass). other: neither (a ravine, or a canal or creek
    missing from the water data)."""
    from shapely import STRtree
    gid = pieces["bridge_id"].values
    has_water = np.zeros(len(pieces), bool)
    for kind, g in water:
        geoms = g.geometry.values
        if not len(geoms):
            continue
        tree = STRtree(geoms)
        idx = tree.query(pieces.geometry.values, predicate="dwithin", distance=tol_m)
        has_water[np.unique(idx[0])] = True
    others = em[~is_bridge(em)].geometry.values
    tree = STRtree(others)
    idx = tree.query(pieces.geometry.values, predicate="crosses")
    has_road = np.zeros(len(pieces), bool)
    has_road[np.unique(idx[0])] = True
    d = pd.DataFrame({"bridge_id": gid, "w": has_water, "r": has_road}).groupby("bridge_id").any()
    kind = np.where(d["w"], "water", np.where(d["r"], "road", "other"))
    table["crosses"] = table["bridge_id"].map(dict(zip(d.index, kind))).fillna("other")
    return table


# --- water from local files -------------------------------------------------------------------

def load_water(sources, region_4326, metric_crs, prov):
    """Each source: {path, layer, where, kind: line|area, origin: {name, url, obtained}}.
    Only features inside the region are read. The origin is required and recorded."""
    out = []
    for i, src in enumerate(sources or []):
        path = src.get("path")
        if not path:
            continue
        o = src.get("origin") or {}
        if not (o.get("name") and o.get("url")):
            raise SystemExit(f"bridges.water[{i}]: origin needs at least name and url (where the file came from)")
        if not os.path.exists(path):
            prov.warn(f"bridges.water[{i}]: {path} not found; water layer skipped")
            continue
        prov.input(f"bridges_water_{i}", path)
        prov.rec.setdefault("bridges_water_origins", []).append({"path": path, **o})
        kw = {"bbox": region_4326}
        if src.get("layer"):
            kw["layer"] = src["layer"]
        if src.get("where"):
            kw["where"] = src["where"]
        g = gpd.read_file(path, **kw)
        if g.empty:
            prov.warn(f"bridges.water[{i}]: no features inside the map")
            continue
        g = g.to_crs(metric_crs)
        out.append((src.get("kind", "line"), g))
        prov.stat(f"bridges_water_{i}_features", int(len(g)))
    return out


def _lines(gdf):
    return poster._lines(gdf)


# --- the map ----------------------------------------------------------------------------------

def make_variants(e, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs):
    bc = cfg.get("bridges") or {}
    pieces, table = group_bridges(e, cfg, flag, metric_crs, float(bc.get("merge_m", 30)), prov=prov)
    if table.empty:
        prov.warn("bridges: no bridge pieces (OSM bridge=yes) inside the report area; bridge map skipped")
        return
    aid = cfg["area"]["id"]
    prov.stat("bridges_physical", int(len(table)))
    region = gpd.GeoSeries([buffer_geom], crs=metric_crs).to_crs(4326)
    water = load_water(bc.get("water"), region, metric_crs, prov)
    pieces, table = crossings_and_names(pieces, table, e, water, cfg, metric_crs, prov)
    counts = table["crosses"].value_counts().to_dict()
    prov.stat("bridges_by_crossing", {k: int(v) for k, v in counts.items()})
    if not water:
        prov.warn("bridges: no water layer, so no bridge can be 'over water'; they show as road or other")
    p = os.path.join(out_dir, f"bridge_groups_{aid}.csv")
    table.drop(columns=["w"]).rename(columns={"street": "label"}).to_csv(
        p, index=False, encoding=(cfg.get("export") or {}).get("csv_encoding", "utf-8-sig"))
    prov.output(p)
    variants = bc.get("variants") or (cfg.get("poster") or {}).get("variants") or []
    if not variants:
        return make(e, pieces, table, water, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs)
    for v in variants:
        c2 = poster.variant_cfg(cfg, v, prov)
        if c2 is not None:
            make(e, pieces, table, water, report_geom, buffer_geom, c2, out_dir, flag, prov, metric_crs,
                 suffix=f"_{v}")


def make(e, pieces, table, water, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs, suffix=""):
    pc = dict(cfg.get("poster") or {})
    bc = cfg.get("bridges") or {}
    cols, _ = classes.colors(cfg)
    th = poster.theme(pc, cols)
    bg, INK, MUTED = th["background"], th["ink"], th["muted"]
    light = sum(to_rgb(bg)) / 3 >= 0.5
    wc = bc.get("water_color", "auto")
    water_col = (mix(bg, "#4f86b0", 0.65) if light else mix(bg, "#5a93bf", 0.75)) if wc == "auto" else wc
    has_water = bool(bc.get("water"))
    strong = strong_color(cols, bg, INK, bc, water_col if has_water else None)   # readable, not water-blue
    if strong != to_hex(cols[-1]):
        prov.stat(f"bridges_color{suffix}", {"palette_top": to_hex(cols[-1]), "used": strong,
                                             "contrast": round(contrast(strong, bg), 2),
                                             "hue_gap_to_water": round(_hue_gap(strong, water_col), 1)})
    street_col = mix(bg, INK, float(bc.get("street_strength", 0.16)))
    top_n = int(bc.get("top_n", 12))
    soft = mix(bg, strong, float(bc.get("other_strength", 0.7)))   # "other" bridges: softer, still visible
    graphs.set_theme(INK, MUTED, th["accent"], classes=list(cols)[:-1] + [strong])  # chart dots match

    em = e.to_crs(metric_crs)
    w_in = float(pc.get("width_in", 18))
    fig = plt.figure(figsize=(w_in, w_in * 1.35), dpi=int(pc.get("dpi", 300)))
    fig.patch.set_facecolor(bg)
    gs = GridSpec(3, 2, figure=fig, height_ratios=[0.07, 0.68, 0.25], hspace=0.08, wspace=0.25,
                  left=0.05, right=0.95, top=float(pc.get("top", 0.97)), bottom=0.05)
    head = fig.add_subplot(gs[0, :]); head.axis("off")
    head.text(0.5, float(pc.get("title_y", 0.65)), bc.get("title", cfg["area"]["title"]), ha="center", va="center",
              **poster.text_kw(pc, "title", w_in, INK, MUTED, bg, bc, list(cols)))
    head.text(0.5, 0.15, bc.get("subtitle", "Bridges and the routes that cross them"), ha="center",
              va="center", **poster.text_kw(pc, "subtitle", w_in, INK, MUTED, bg, bc, list(cols)))
    htr = bc.get("how_to_read", HOW_TO_READ)
    if htr:
        head.text(0.5, float(pc.get("how_to_read_y", -0.12)), str(htr).strip(), ha="center", va="center",
                  **poster.text_kw(pc, "how_to_read", w_in, INK, MUTED, bg, bc, list(cols)))

    ax = fig.add_subplot(gs[1, :])
    ax.set_facecolor(bg); ax.set_aspect("equal"); ax.axis("off")
    # 1. every street, faint (orientation only)
    ax.add_collection(LineCollection(_lines(em), colors=street_col,
                                     linewidths=float(bc.get("street_width", 0.25)), zorder=1))
    # 2. water
    for kind, g in water:
        if kind == "area":                     # sea, lakes: under the streets, so piers and shore roads show
            g.plot(ax=ax, color=water_col, alpha=float(bc.get("water_area_alpha", 0.35)), linewidth=0, zorder=0.5)
        else:
            base = float(bc.get("water_width", 1.5))
            size_col = bc.get("water_size_field", "UPLAND_SKM")    # HydroRIVERS: upstream area (km²)
            if size_col in g.columns:          # wider for bigger rivers (log of upstream area)
                a = np.log10(pd.to_numeric(g[size_col], errors="coerce").clip(lower=1).fillna(1))
                span = max(float(a.max() - a.min()), 1e-9)
                lw = base * (0.5 + 2.5 * (a - a.min()) / span)
                segs_w, lws = [], []
                for w_, geom in zip(lw.values, g.geometry):
                    for part in getattr(geom, "geoms", [geom]):
                        segs_w.append(np.asarray(part.coords)[:, :2]); lws.append(float(w_))
                ax.add_collection(LineCollection(segs_w, colors=water_col, linewidths=lws,
                                                 zorder=2, capstyle="round", joinstyle="round"))
            else:
                ax.add_collection(LineCollection(_lines(g), colors=water_col, linewidths=base,
                                                 zorder=2, capstyle="round"))
    # 3. bridges on top: width by the shortest-route use (rank among the city's bridges)
    lw_min, lw_max = map(float, bc.get("bridge_widths", [1.2, 5.0]))
    m = cfg["inputs"]["metric"]
    v = np.log10(pieces[m].clip(lower=1e-12))
    pct = v.rank(pct=True).fillna(0).values
    order = np.argsort(pct)                             # strongest drawn last, on top
    segs, widths = [], []
    for i in order:
        g = pieces.geometry.iloc[i]
        for part in getattr(g, "geoms", [g]):
            segs.append(np.asarray(part.coords)[:, :2]); widths.append(lw_min + (lw_max - lw_min) * pct[i])
    ax.add_collection(LineCollection(segs, colors=bg, linewidths=[w + 2.0 for w in widths],
                                     zorder=3, capstyle="butt"))      # a thin gap around each bridge
    ax.add_collection(LineCollection(segs, colors=strong, linewidths=widths, zorder=4, capstyle="butt"))
    # a dot per bridge, sized by its route use: bridges are short (tens of metres), so on a whole-city
    # map the line alone is a tick; the dot makes every bridge visible and the busiest stand out
    cx = pieces.dissolve(by="bridge_id").geometry.centroid
    tv = np.log10(table.set_index("bridge_id")["btw_length_weighted"].clip(lower=1e-12))
    tp = tv.rank(pct=True).reindex(cx.index).fillna(0).values
    s_min, s_max = map(float, bc.get("dot_sizes", [6, 90]))
    sz = s_min + (s_max - s_min) * tp ** 1.5
    kinds = table.set_index("bridge_id")["crosses"].reindex(cx.index).fillna("other").values
    for kind in ("other", "road", "water"):            # water last, on top
        sel = np.where(kinds == kind)[0]
        sel = sel[np.argsort(tp[sel])]
        if not len(sel):
            continue
        if kind == "water":                            # over water: filled dot
            ax.scatter(cx.x.values[sel], cx.y.values[sel], s=sz[sel], color=strong, edgecolors=bg,
                       linewidths=0.6, zorder=5)
        elif kind == "road":                           # over a road: a ring
            ax.scatter(cx.x.values[sel], cx.y.values[sel], s=sz[sel], facecolors=bg, edgecolors=strong,
                       linewidths=1.4, zorder=5)
        else:                                          # other: a smaller, softer dot
            ax.scatter(cx.x.values[sel], cx.y.values[sel], s=sz[sel] * 0.6, color=soft,
                       edgecolors=bg, linewidths=0.4, zorder=5)
    # frame: same as the city poster (extent, round map, centre, radius)
    ex = pc.get("extent", "report")
    from shapely.geometry import box as _box
    rep_e = em[em[flag]]
    ext = _box(*rep_e.total_bounds) if ex == "network" else (report_geom if ex == "report" else buffer_geom)
    x0, y0, x1, y1 = ext.bounds
    pad = 0.02 * max(x1 - x0, y1 - y0)
    ax.set_xlim(x0 - pad, x1 + pad); ax.set_ylim(y0 - pad, y1 + pad)
    circle = None
    if pc.get("map_shape", "box") == "round":
        mids = rep_e.geometry.interpolate(0.5, normalized=True)
        circle = poster._round_map(ax, ext, pc, cfg, metric_crs, bg, MUTED,
                                   pts=np.column_stack([mids.x.values, mids.y.values]))

    # numbers on the busiest bridges, keyed to the chart (same placement rules as the poster)
    lab_e = pieces.assign(name=pieces["street_label"], ref=None)
    pcn = dict(pc, label_style="numbers", label_top_n=top_n, graph_top_n=top_n,
               label_soft_strength=float(bc.get("other_strength", 0.7)))   # numbers match the dots
    pcn.pop("label_list_pos", None)
    styles = {int(r): {"water": "filled", "road": "ring"}.get(k, "soft")       # same code as the dots
              for r, k in zip(table["rank"], table["crosses"])}
    on_map = poster._labels(ax, fig, lab_e, flag, table[["street"]], cfg, pcn, metric_crs, w_in, INK, bg,
                            circle, num_color=strong, num_styles=styles)

    # legend
    ls = float(pc.get("legend_scale", 1.1))
    handles = [Line2D([], [], color=strong, lw=0, marker="o", ms=8, markeredgecolor=bg,
                      label="bridge over water"),
               Line2D([], [], color=bg, lw=0, marker="o", ms=8, markeredgecolor=strong, markeredgewidth=1.4,
                      label="bridge over a road (overpass)"),
               Line2D([], [], color=soft, lw=0, marker="o", ms=6, markeredgecolor=bg,
                      label="other (ravine, or water not in the data)"),
               Line2D([], [], color=INK, lw=0, marker="o", ms=3, markeredgecolor=bg,
                      label="size: how many routes would cross it"),
               Line2D([], [], color=street_col, lw=1.2, label="other streets")]
    if water:
        handles.append(Line2D([], [], color=water_col, lw=2.5, label="rivers and water"))
    leg_kw = {"bbox_to_anchor": tuple(pc["legend_anchor"])} if pc.get("legend_anchor") else {}
    leg = ax.legend(handles=handles, loc=pc.get("legend_loc", "lower left"), frameon=False, **leg_kw,
                    fontsize=w_in * 0.45 * ls, labelcolor=INK, handlelength=2.6)

    # chart and summary
    low = GridSpec(1, 2, figure=fig, left=0.2, right=0.95, top=0.24, bottom=0.07, wspace=0.3)
    ax1 = fig.add_subplot(low[0, 0]); ax1.set_facecolor("none")
    ms = float(bc.get("chart_marker_size", 34))        # chart dots: same symbols as the map legend
    chart_styles = {
        "water": dict(s=ms, color=strong, edgecolors=bg, linewidths=0.6),         # filled
        "road": dict(s=ms, facecolors=bg, edgecolors=strong, linewidths=1.3),     # ring
        "other": dict(s=ms * 0.6, color=soft, edgecolors=bg, linewidths=0.4),     # smaller, softer
    }
    graphs.lollipop(ax1, table, top_n, numbered=True, on_map=on_map, what="bridges",
                    kind_col="crosses", kind_styles=chart_styles)
    ax2 = fig.add_subplot(low[0, 1]); ax2.axis("off")
    share = table["w"].head(top_n).sum() / max(table["w"].sum(), 1e-12) * 100
    km = table["length_m"].sum() / 1000
    ct = table["crosses"].value_counts()
    lines = [f"{len(table):,} bridges in the network ({km:,.1f} km of bridge)",
             f"over water {ct.get('water', 0):,} · over a road {ct.get('road', 0):,} · other {ct.get('other', 0):,}",
             f"The top {min(top_n, len(table))} carry {share:.0f} % of all route use on bridges.",
             ""] + str(bc.get("definition_note", DEFINITION_NOTE)).strip().splitlines()
    ax2.text(0.0, 0.95, "\n".join(lines), transform=ax2.transAxes, ha="left", va="top",
             fontsize=w_in * 0.5, color=INK, linespacing=1.7)
    prov.stat("bridges_top_share_pct", round(float(share), 1))

    stats = (f"{len(table):,} bridges · {int(len(pieces)):,} bridge pieces · "
             f"OSM snapshot {cfg['inputs']['osm_snapshot_date']}")
    cf = dict(cfg)                                      # the poster credits plus the bridge map's own
    if bc.get("credits_extra"):                         # (e.g. the rivers)
        cf["credits"] = (cfg.get("credits", "").strip() + " " + str(bc["credits_extra"]).strip()).strip()
    poster.footer(fig, cf, w_in, INK, MUTED, bg, stats, over=bc, palette=list(cols))
    for f in pc.get("formats", ["png", "pdf"]):
        p = os.path.join(out_dir, f"bridges_map_{cfg['area']['id']}{suffix}.{f}")
        fig.savefig(p, facecolor=bg)
        prov.output(p)
    plt.close(fig)

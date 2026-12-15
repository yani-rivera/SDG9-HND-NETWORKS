"""Zoom-loaded web viewer: index.html + app.js + style.css + data/.

- data/overview.geojson   always loaded (top edges + main road classes)
- data/chunks/*.geojson   loaded per grid cell when zoomed in (all other edges)
- data/meta.json          title, classes, colours, citation, layer list
Needs a web server (GitHub Pages, or `python -m http.server` locally).
"""
import json
import math
import os
import shutil

import numpy as np
import geopandas as gpd
import pandas as pd
import yaml

import classes

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "viewer_template")


def _round_coords(geom, nd):
    def rnd(c):
        return [round(c[0], nd), round(c[1], nd)]
    if geom.geom_type == "LineString":
        return {"type": "LineString", "coordinates": [rnd(c) for c in geom.coords]}
    return {"type": "MultiLineString", "coordinates": [[rnd(c) for c in p.coords] for p in geom.geoms]}


def _features(df, nd, m, rk, cls, flag):
    feats = []
    for r in df.itertuples(index=False):
        g = r.geometry
        if g is None or g.is_empty:
            continue
        p = {
            "id": r.edge_id, "o": int(r.osm_id),
            "n": "" if _isnull(r.name) else str(r.name),
            "r": "" if _isnull(getattr(r, "ref", None)) else str(r.ref),
            "c": str(getattr(r, cls)), "l": round(float(r.length_m), 1),
            "b": float(getattr(r, m)), "k": int(getattr(r, rk)), "cl": int(r.cls_ix),
            "in": int(bool(getattr(r, flag))),
        }
        if hasattr(r, "bridge"):
            p["br"] = int(str(r.bridge).strip().lower() in ("1", "t", "true", "yes"))
        if hasattr(r, "restricted_access"):
            p["ra"] = int(bool(r.restricted_access)) if not _isnull(r.restricted_access) else 0
        feats.append({"type": "Feature", "properties": p, "geometry": _round_coords(g, nd)})
    return feats


def _isnull(v):
    return v is None or (isinstance(v, float) and math.isnan(v))


def _write_geojson(path, feats):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"type": "FeatureCollection", "features": feats}, fh, ensure_ascii=False,
                  separators=(",", ":"))


def _citation(cfg):
    vc = cfg.get("viewer") or {}
    cite = dict(cfg.get("cite") or {})
    path = vc.get("cite_from")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            c = yaml.safe_load(fh) or {}
        authors = c.get("authors") or []
        names = [" ".join(x for x in (a.get("given-names"), a.get("family-names")) if x) for a in authors]
        cite.update({k: v for k, v in {
            "authors": ", ".join(n for n in names if n), "title": c.get("title"),
            "version": str(c.get("version") or ""), "doi": c.get("doi")}.items() if v})
    return cite


BASEMAPS = {
    # no tiles: the streets are the map (no key, no third party, works offline)
    "none": {},
    # OpenStreetMap standard tiles: fine for light use with attribution (OSMF tile usage policy)
    "osm": {"url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png", "max_zoom": 19,
            "attribution": "&copy; OpenStreetMap contributors"},
}


def _basemap(vc):
    b = vc.get("basemap", "none")
    if isinstance(b, str):
        if b not in BASEMAPS:
            raise SystemExit(f"viewer.basemap: '{b}' unknown (none, osm, or a dict with url/attribution)")
        return dict(BASEMAPS[b])
    if not b.get("url") or not b.get("attribution"):
        raise SystemExit("viewer.basemap: a custom basemap needs url and attribution")
    return dict(b)


def _update_cities(vdir, entry):
    """Add or replace this city in <site>/data/cities.json; drop entries whose folder is gone."""
    path = os.path.join(vdir, "data", "cities.json")
    cities = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            cities = json.load(fh).get("cities", [])
    cities = [c for c in cities
              if os.path.exists(os.path.join(vdir, "data", str(c.get("id")), "meta.json"))]
    ids = [c.get("id") for c in cities]
    if entry["id"] in ids:
        cities[ids.index(entry["id"])] = entry          # keep its place in the list
    else:
        cities.append(entry)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"cities": cities}, fh, ensure_ascii=False, indent=1)
    return cities


def _host(url):
    from urllib.parse import urlparse
    u = urlparse(url.replace("{s}", "a"))
    host = u.netloc
    if "{s}" in url.split("/")[2]:
        host = "*." + host.split(".", 1)[1]
    return f"{u.scheme}://{host}"


def _start_view(cfg, vc, min_zoom, prov):
    """Where the map is centred when it opens: viewer.start.center [lon, lat], else the first entry
    of places.items (the city centre); else null (whole area, as before). Zoom: viewer.start.zoom if
    set, else the zoom that fits viewer.start.radius_km around the centre (default 5)."""
    st = vc.get("start") or {}
    if st.get("center"):
        lon, lat = map(float, st["center"])
        src = "viewer.start.center"
    else:
        items = (cfg.get("places") or {}).get("items") or []
        if not items:
            return None
        lon, lat = float(items[0]["lon"]), float(items[0]["lat"])
        src = f"places.items[0] ({items[0].get('name', '')})"
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise SystemExit(f"viewer start: lon/lat out of range: {lon}, {lat} (from {src}; [lon, lat] order)")
    z = int(st["zoom"]) if st.get("zoom") is not None else None
    # opening view: the zoom that fits a circle of radius_km around the centre (default 5 km,
    # the city core); radius_km: null = the whole area as before; zoom wins when set
    rk = st.get("radius_km", 5)
    rk = float(rk) if rk is not None else None
    if rk is not None and rk <= 0:
        raise SystemExit(f"viewer.start.radius_km must be > 0 (got {rk}); null = whole area")
    prov.stat("viewer_start", {"center_lonlat": [lon, lat], "zoom": z, "radius_km": rk, "from": src})
    return {"center": [lat, lon], "zoom": z, "radius_km": rk}


def _bridge_colors(cfg, theme_colors, th):
    """bridge, bridge_soft and bridge_soft_text for one theme, as on the bridge map."""
    import copy
    import bridges as _b
    import poster as _p
    from matplotlib.colors import to_hex
    if isinstance(theme_colors, (list, tuple)):
        cl = list(theme_colors)
    else:                                   # a palette spec ({spec: ...}): resolve it like the poster
        c2 = copy.deepcopy(cfg)
        c2.setdefault("classes", {})["colors"] = theme_colors
        cl = list(classes.colors(c2)[0])
    bc = cfg.get("bridges") or {}
    bg, ink = th["background"], th["ink"]
    strong = _b.strong_color(cl, bg, ink, bc)
    soft = _b.mix(bg, strong, float(bc.get("other_strength", 0.7)))
    soft_txt = max((bg, ink), key=lambda c: _p._contrast(c, soft))
    return {"bridge": to_hex(strong), "bridge_soft": to_hex(soft), "bridge_soft_text": to_hex(soft_txt)}


def _themes(cfg, cols, wid):
    """{name: {dark, colors, widths}} for the viewer's theme switch."""
    import copy
    import palette
    t = cfg.get("themes") or {}
    names = (cfg.get("viewer") or {}).get("themes") or palette.theme_names(cfg)
    out = {}
    for n in names:
        if n in t:
            import poster as _p
            pc = {"theme": t[n].get("theme", "light")}
            pc.update({k: t[n][k] for k in ("background", "buffer", "ink") if k in t[n]})
            cl = t[n]["colors"]
            if isinstance(cl, (list, tuple)):
                pal = list(cl)
            else:                           # a palette spec: resolve it as the poster does
                c2 = copy.deepcopy(cfg)
                c2.setdefault("classes", {})["colors"] = cl
                pal = list(classes.colors(c2)[0])
            th = _p.theme(pc, pal)          # background / buffer / ink may use palette:N, lighter, darker
            br = _bridge_colors(cfg, cl, th)
            out[n] = {"dark": t[n].get("theme") == "dark", "colors": cl,
                      "widths": t[n].get("widths") or wid,
                      "background": th["background"], "buffer": th["buffer"],
                      # labels stay neutral (ink) so they don't read as streets; override per theme if needed
                      "label": t[n].get("label_color"),
                      "street_label": t[n].get("street_label_color"), **br}
    if not out:
        out["default"] = {"dark": (cfg.get("poster") or {}).get("theme") == "dark",
                          "colors": cols, "widths": wid}
    return out


class _QuietProv:
    """Forwards warnings only: the bridge map already records the water inputs and stats."""
    def __init__(self, prov):
        self._p = prov
        self.rec = {}

    def warn(self, msg):
        self._p.warn(msg)

    def input(self, *a, **k):
        pass

    def stat(self, *a, **k):
        pass


def _bridges(e, cfg, flag, prov, metric_crs, buffer_geom, ddir, nd):
    """bridges.geojson: one point per physical bridge (same grouping and crossing types as the
    bridge map), sorted so the strongest draw last. Needs bridges.make; viewer.bridges: false turns
    it off. Returns (count, top_n) or None."""
    bc = cfg.get("bridges") or {}
    if not bc.get("make") or (cfg.get("viewer") or {}).get("bridges", True) is False:
        return None
    import bridges as _b
    # same grouping and names as the bridge map (bridge_names: corrections CSV, bridge:name, ...);
    # quiet prov: warnings come through, the bridge map already records the inputs and stats
    pieces, table = _b.group_bridges(e, cfg, flag, metric_crs, float(bc.get("merge_m", 30)),
                                     prov=_QuietProv(prov))
    if table.empty:
        return None
    region = gpd.GeoSeries([buffer_geom], crs=metric_crs).to_crs(4326)
    water = _b.load_water(bc.get("water"), region, metric_crs, _QuietProv(prov))
    pieces, table = _b.crossings_and_names(pieces, table, e, water, cfg, metric_crs, _QuietProv(prov))
    top_n = int(bc.get("top_n", 12))
    pct = np.log10(table["btw_length_weighted"].clip(lower=1e-12)).rank(pct=True).fillna(0)
    has_ids = "osm_id" in pieces.columns
    has_zone = "zone" in pieces.columns and pieces["zone"].nunique() > 1
    order = {"o": 0, "r": 1, "w": 2}
    feats = []
    for r, p_ in zip(table.itertuples(index=False), pct.values):
        x = {"water": "w", "road": "r"}.get(str(r.crosses), "o")
        props = {"k": int(r.rank), "n": str(r.street), "x": x, "l": round(float(r.length_m), 1),
                 "b": float(r.btw_length_weighted), "p": round(float(p_), 4)}
        if int(r.rank) <= top_n:
            props["t"] = 1
        ns = str(getattr(r, "name_source", "") or "")
        if ns:
            props["ns"] = ns                       # which rule named it (see bridge_names.py)
        on = getattr(r, "osm_name", "")
        if not _isnull(on) and str(on).strip() and str(on).strip() != str(r.street):
            props["on"] = str(on).strip()          # the street name the OSM piece carries
        if has_ids:
            props["o"] = [i for i in str(r.osm_ids).split(";") if i.isdigit()][:5]
        if has_zone and str(r.zone) != "outside zones":
            props["z"] = str(r.zone)
        feats.append({"type": "Feature", "properties": props,
                      "geometry": {"type": "Point", "coordinates": [round(float(r.lon), nd), round(float(r.lat), nd)]}})
    feats.sort(key=lambda f: (order[f["properties"]["x"]], f["properties"]["p"]))
    p = os.path.join(ddir, "bridges.geojson")
    _write_geojson(p, feats)
    prov.stat("viewer_bridges", {"points": len(feats), "kb": round(os.path.getsize(p) / 1e3, 1)})
    return len(feats), top_n


def _sea(cfg, vc, prov, metric_crs, buffer_geom, ddir):
    """sea.geojson: water areas around the city (simplified, WGS84); True if written."""
    import bridges as _b
    srcs = vc.get("sea")
    if srcs is None:
        srcs = [w for w in ((cfg.get("bridges") or {}).get("water") or []) if w.get("kind") == "area"]
    elif isinstance(srcs, dict):
        srcs = [srcs]
    if not srcs:
        return False
    margin = float(vc.get("sea_margin_km", 30)) * 1000            # beyond the map, so panning stays blue
    region = gpd.GeoSeries([buffer_geom.buffer(margin)], crs=metric_crs).to_crs(4326).total_bounds
    areas = [g for _, g in _b.load_water(srcs, tuple(region), metric_crs, _QuietProv(prov))]
    if not areas:
        return False
    geom = gpd.GeoSeries(pd.concat([a.geometry for a in areas]), crs=metric_crs).union_all()
    geom = geom.intersection(buffer_geom.buffer(margin).envelope).simplify(float(vc.get("sea_simplify_m", 30)))
    if geom.is_empty:
        return False
    g4 = gpd.GeoSeries([geom], crs=metric_crs).to_crs(4326).iloc[0]
    p = os.path.join(ddir, "sea.geojson")
    import shapely
    from shapely.geometry import mapping
    g4 = shapely.set_precision(g4, 1e-4)                          # ~10 m: plenty for a background fill
    _write_geojson(p, [{"type": "Feature", "properties": {}, "geometry": mapping(g4)}])
    for i, src in enumerate(srcs):
        if src.get("path") and os.path.exists(src["path"]):
            prov.input(f"viewer_sea_{i}", src["path"])
    prov.stat("viewer_sea_kb", round(os.path.getsize(p) / 1e3, 1))
    return True


def make(e, report_geom, buffer_geom, cfg, out_dir, flag, prov, metric_crs, inter=None):
    vc = cfg.get("viewer") or {}
    m, rk, cls = cfg["inputs"]["metric"], cfg["inputs"]["rank"], cfg["inputs"]["class_field"]
    nd = int(vc.get("coord_decimals", 5))
    # one site, one data folder per city: <site>/data/<area.id>/ + <site>/data/cities.json
    # viewer.site_dir shared by several configs = one viewer with a city switch;
    # unset = <output>/viewer with this city only (what goes into the city's Zenodo record)
    cid = str(cfg["area"]["id"])
    shared = bool(vc.get("site_dir"))
    vdir = vc.get("site_dir") or os.path.join(out_dir, "viewer")
    ddir = os.path.join(vdir, "data", cid)
    cdir = os.path.join(ddir, "chunks")
    if not shared and os.path.isdir(vdir):
        shutil.rmtree(vdir)
    elif os.path.isdir(ddir):
        shutil.rmtree(ddir)          # only this city; the others stay
    os.makedirs(cdir)

    b, log = classes.breaks(e.loc[e[flag], m], cfg)
    e = e.copy()
    e["cls_ix"] = classes.classify(e[m], b, log)
    cols, wid = classes.colors(cfg)

    ov = vc.get("overview") or {}
    q = e.loc[e[flag], m].quantile(float(ov.get("min_quantile", 0.9)))
    in_ov = (e[m] >= q) | e[cls].isin(ov.get("plus_classes", []))
    w = e.to_crs(4326)

    feats = _features(w[in_ov], nd, m, rk, cls, flag)
    p = os.path.join(ddir, "overview.geojson")
    _write_geojson(p, feats)
    ov_mb = os.path.getsize(p) / 1e6
    prov.stat("viewer_overview_mb", round(ov_mb, 2))
    if ov_mb > float(vc.get("max_overview_mb", 3)):
        prov.warn(f"viewer: overview is {ov_mb:.1f} MB; raise overview.min_quantile")

    # chunks: grid in the metric CRS, cell index from each edge midpoint
    ch = vc.get("chunks") or {}
    size = float(ch.get("grid_km", 2)) * 1000
    rest = e[~in_ov]
    mid = rest.to_crs(metric_crs).geometry.interpolate(0.5, normalized=True)
    ix = np.floor(mid.x / size).astype(int).values
    iy = np.floor(mid.y / size).astype(int).values
    rest_w = w[~in_ov]
    cells = {}
    for key in sorted(set(zip(ix, iy))):
        sel = (ix == key[0]) & (iy == key[1])
        sub = rest_w[sel]
        name = f"{key[0]}_{key[1]}"
        _write_geojson(os.path.join(cdir, f"{name}.geojson"), _features(sub, nd, m, rk, cls, flag))
        minx, miny, maxx, maxy = sub.total_bounds
        cells[name] = [round(minx, 5), round(miny, 5), round(maxx, 5), round(maxy, 5)]
    prov.stat("viewer_chunks", len(cells))

    # background: every other street, simplified, geometry only, not clickable
    bgc = vc.get("background") or {}
    if bgc.get("make", True) and len(rest):
        tol = float(bgc.get("simplify_m", 10))
        bnd_ = int(bgc.get("decimals", 4))
        geo = rest.to_crs(metric_crs).geometry.simplify(tol, preserve_topology=False)
        geo = gpd.GeoSeries(geo.values, crs=metric_crs).to_crs(4326)
        from shapely.geometry import MultiLineString
        bfeats = []
        for key in sorted(set(zip(ix, iy))):          # one merged feature per grid cell
            sel = (ix == key[0]) & (iy == key[1])
            parts = []
            for g in geo[sel]:
                if g is None or g.is_empty:
                    continue
                parts.extend(getattr(g, "geoms", [g]))
            if parts:
                bfeats.append({"type": "Feature", "properties": {},
                               "geometry": _round_coords(MultiLineString(parts), bnd_)})
        p = os.path.join(ddir, "background.geojson")
        _write_geojson(p, bfeats)
        prov.stat("viewer_background_mb", round(os.path.getsize(p) / 1e6, 2))

    # context: e.g. Honduras municipalities (adm02) as outlines with their names
    ctx = vc.get("context") or {}
    if ctx.get("path"):
        if not os.path.exists(ctx["path"]):
            prov.warn(f"viewer.context: {ctx['path']} not found; skipped")
        else:
            prov.input("viewer_context", ctx["path"])
            cg = gpd.read_file(ctx["path"], layer=ctx.get("layer")).to_crs(metric_crs)
            if ctx.get("clip_km", 15) is not None:
                cg = cg[cg.intersects(buffer_geom.buffer(float(ctx.get("clip_km", 15)) * 1000))]
            cg["geometry"] = cg.geometry.simplify(float(ctx.get("simplify_m", 50)))
            lf = ctx.get("label_field")
            if lf and lf not in cg.columns:
                prov.warn(f"viewer.context: label_field '{lf}' not in {list(cg.columns)}; no labels")
                lf = None
            out_ = gpd.GeoDataFrame({"label": cg[lf].astype(str) if lf else ""},
                                    geometry=cg.geometry.boundary, crs=metric_crs).to_crs(4326)
            p = os.path.join(ddir, "context.geojson")
            _write_geojson(p, [{"type": "Feature", "properties": {"label": r.label},
                                "geometry": _round_coords(r.geometry, 4)}
                               for r in out_.itertuples() if r.geometry is not None and not r.geometry.is_empty])
            prov.stat("viewer_context_features", len(out_))

    # sea / lakes: water areas, drawn under everything (coastal cities). Source: viewer.sea
    # (same format as bridges.water: path, kind: area, origin) or, if absent, the kind: area
    # entries of bridges.water, so the bridge map and the viewer show the same sea.
    has_sea = _sea(cfg, vc, prov, metric_crs, buffer_geom, ddir)

    # street names of the main corridors, as permanent labels from a given zoom
    sl = vc.get("street_labels") or {}
    street_labels = []
    if sl.get("top_n", 30):
        from streets import aggregate, street_key
        top_streets = aggregate(e, cfg, flag)["street"].head(int(sl.get("top_n", 30)))
        rep = e[e[flag]].copy()
        rep["street"] = street_key(rep)
        rep = rep[rep["street"].isin(set(top_streets))]
        for name, sub in rep.groupby("street"):
            g = sub.loc[sub["length_m"].idxmax()]
            pt = gpd.GeoSeries([g.geometry], crs=e.crs).to_crs(metric_crs).interpolate(0.5, normalized=True) \
                .to_crs(4326).iloc[0]
            street_labels.append({"name": str(name), "lat": round(pt.y, 5), "lon": round(pt.x, 5)})
        prov.stat("viewer_street_labels", len(street_labels))

    # intersections (real junctions only, inside the report area), loaded when switched on
    has_inter = False
    if inter is not None and len(inter):
        xi = inter[inter["is_intersection"] & inter[flag]]
        feats = []
        for r, cls_name in zip(xi.itertuples(), xi["class"]):
            p = {"s": int(r.n_streets), "l": int(r.legs), "h": int(bool(r.hotspot)), "n": str(r.streets),
                 "c": str(cls_name)}
            b = r.node_betweenness
            if b == b:
                p["b"] = float(b)
            feats.append({"type": "Feature", "properties": p,
                          "geometry": {"type": "Point", "coordinates": [round(r.geometry.x, 5), round(r.geometry.y, 5)]}})
        p_ = os.path.join(ddir, "intersections.geojson")
        _write_geojson(p_, feats)
        has_inter = True
        prov.stat("viewer_intersections", {"points": len(feats), "mb": round(os.path.getsize(p_) / 1e6, 2)})

    # bridges: one point per physical bridge, loaded when the layer is switched on
    br_info = _bridges(e, cfg, flag, prov, metric_crs, buffer_geom, ddir, nd)

    # top N and boundaries
    top = w.nsmallest(int(vc.get("show_top_n", 100)), rk)
    _write_geojson(os.path.join(ddir, "top.geojson"), _features(top, nd, m, rk, cls, flag))
    has_buffer = buffer_geom.difference(report_geom).area > 1.0       # m²; none when both are the same
    kinds = ["metro", "buffer"] if has_buffer else ["metro"]
    geoms = [report_geom, buffer_geom] if has_buffer else [report_geom]
    bnd = gpd.GeoDataFrame({"kind": kinds}, geometry=geoms, crs=metric_crs).to_crs(4326)
    bnd.to_file(os.path.join(ddir, "boundaries.geojson"), driver="GeoJSON")

    sig = cfg.get("signature") or {}
    logo_name = None
    if sig.get("logo") and os.path.exists(sig["logo"]):
        logo_name = "logo" + os.path.splitext(sig["logo"])[1]
        shutil.copy(sig["logo"], os.path.join(vdir, logo_name))

    basemap = _basemap(vc)
    start = _start_view(cfg, vc, int(ch.get("min_zoom", 14)), prov)
    minx, miny, maxx, maxy = gpd.GeoSeries([buffer_geom], crs=metric_crs).to_crs(4326).total_bounds
    meta = {
        "title": cfg["area"]["title"], "subtitle": cfg["area"].get("subtitle", ""),
        "bounds": [[miny, minx], [maxy, maxx]],
        "start": start,
        "colors": cols, "widths": wid, "min_zoom": int(ch.get("min_zoom", 14)),
        "cells": cells, "snapshot": str(cfg["inputs"]["osm_snapshot_date"]),
        "credits": (cfg.get("credits") or "").strip(),
        "author": sig.get("author", ""), "orcid": sig.get("orcid", ""), "logo": logo_name,
        "cite": _citation(cfg), "about": (vc.get("about") or "").strip(),
        "has_restricted": "restricted_access" in e.columns,
        "themes": _themes(cfg, cols, wid),
        "basemap": basemap,
        "has_background": os.path.exists(os.path.join(ddir, "background.geojson")),
        "has_context": os.path.exists(os.path.join(ddir, "context.geojson")),
        "has_sea": has_sea,
        "sea_colors": {"light": (vc.get("sea_colors") or {}).get("light", "#dfe4e2"),
                       "dark": (vc.get("sea_colors") or {}).get("dark", "#0e1622")},
        "has_intersections": has_inter,
        "street_labels": street_labels,
        "street_labels_min_zoom": int(sl.get("min_zoom", 13)),
        "places": [{"name": str(pl["name"]), "lat": float(pl["lat"]), "lon": float(pl["lon"])}
                   for pl in (cfg.get("places") or {}).get("items", [])],
        "context_name": (vc.get("context") or {}).get("name", "Municipalities"),
        "default_theme": (cfg.get("themes") or {}).get("default", "default"),
        "has_buffer": bool(has_buffer),
        "boundary_label": vc.get("boundary_label", "Metro boundary"),
        "buffer_label": vc.get("buffer_label", "Buffer"),
        "has_bridges": br_info is not None,
        "bridges_count": br_info[0] if br_info else 0,
        "bridges_top_n": br_info[1] if br_info else 0,
    }
    with open(os.path.join(ddir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)

    # index.html: allow images only from the chosen basemap host (none = only this site)
    with open(os.path.join(TEMPLATE_DIR, "index.html"), encoding="utf-8") as fh:
        html = fh.read()
    my_hosts = sorted({_host(u) for u in (basemap.get("url"), basemap.get("dark_url")) if u})
    cities = _update_cities(vdir, {"id": cid, "name": vc.get("city_name") or cfg["area"]["title"],
                                   "img_hosts": my_hosts})
    hosts = sorted({h for c in cities for h in c.get("img_hosts", [])})
    html = html.replace("__IMG_SRC__", " ".join(hosts))
    prov.stat("viewer_cities", [c["id"] for c in cities])
    with open(os.path.join(vdir, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    for f in ("app.js", "style.css"):
        shutil.copy(os.path.join(TEMPLATE_DIR, f), os.path.join(vdir, f))
    shutil.copytree(os.path.join(TEMPLATE_DIR, "vendor"), os.path.join(vdir, "vendor"), dirs_exist_ok=True)
    prov.output(vdir)
    return vdir

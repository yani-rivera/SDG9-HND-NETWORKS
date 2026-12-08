"""Classify intersections by how many STREETS meet, not how many edges touch.

Street identity: ref, else name, else (unnamed ways) "way:<osm_id>".
1. Per node: legs (edges touching it) and the set of streets.
2. Nodes within merge_radius_m that share at least one street are merged into one
   intersection (dual carriageways, roundabouts); legs are recounted as edges leaving the group.
3. Class: dead end (1 leg), continuation (one street passing through: not an intersection),
   name change (2 legs, 2 streets), then 2 / 3 / 4 / 5+ streets.
4. Hotspots: 3+ streets AND node betweenness in the top share (if node metrics are available).
"""
import geopandas as gpd
import numpy as np
import pandas as pd

from streets import street_key

ID_CANDIDATES = ("node_id", "osmid", "osm_id", "id", "node")


def _street_ids(e):
    k = pd.Series(street_key(e), index=e.index).astype(str)
    return k.where(k != "", "way:" + e["osm_id"].astype(str))


def _union_find(n):
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    return find, union


def _node_table(nodes, cfg, prov):
    """Node id -> point and node betweenness, if the nodes file allows it."""
    ic = cfg.get("intersections") or {}
    if nodes is None:
        return None, None
    idf = ic.get("node_id_field") or next((c for c in ID_CANDIDATES if c in nodes.columns), None)
    if idf is None:
        prov.warn(f"intersections: no node id column in nodes (has {list(nodes.columns)})")
        return None, None
    mf = ic.get("node_metric") or next((c for c in nodes.columns
                                         if "betweenness" in c.lower() and "rank" not in c.lower()), None)
    n = nodes.copy()
    n["nid"] = pd.to_numeric(n[idf], errors="coerce").astype("Int64")
    return n.set_index("nid"), mf


def classify(e, nodes, zones_gdf, cfg, flag, metric_crs, prov):
    ic = cfg.get("intersections") or {}
    radius = float(ic.get("merge_radius_m", 15))
    top_share = float(ic.get("hotspot_top_share", 0.10))

    em = e.to_crs(metric_crs)
    sid = _street_ids(em)

    # 1. incidence: every edge end (u and v); a self-loop counts twice
    ends = pd.DataFrame({"nid": pd.concat([em["u"], em["v"]], ignore_index=True).astype("Int64"),
                         "edge": np.concatenate([em.index.values, em.index.values]),
                         "street": pd.concat([sid, sid], ignore_index=True)})
    legs = ends.groupby("nid").size()
    streets = ends.groupby("nid")["street"].agg(lambda s: frozenset(s))

    # node points: from the nodes file, else from edge end points
    ntab, nmetric = _node_table(nodes, cfg, prov)
    if ntab is not None:
        pts = ntab.to_crs(metric_crs).geometry.reindex(legs.index)
    else:
        first = gpd.GeoSeries([g.interpolate(0) for g in em.geometry], crs=metric_crs)
        last = gpd.GeoSeries([g.interpolate(1, normalized=True) for g in em.geometry], crs=metric_crs)
        pts = pd.concat([pd.Series(first.values, index=em["u"].astype("Int64").values),
                         pd.Series(last.values, index=em["v"].astype("Int64").values)])
        pts = gpd.GeoSeries(pts[~pts.index.duplicated()], crs=metric_crs).reindex(legs.index)
    ok = pts.notna()
    nid = legs.index[ok.values]
    P = gpd.GeoDataFrame({"nid": nid, "legs": legs[ok].values, "streets": streets[ok].values},
                         geometry=pts[ok].values, crs=metric_crs).reset_index(drop=True)

    # 2. merge nearby junction nodes that share a street
    cand = P[P["legs"] >= 3].copy()
    find, union = _union_find(len(P))
    if len(cand) > 1 and radius > 0:
        buf = gpd.GeoDataFrame(geometry=cand.geometry.buffer(radius), index=cand.index, crs=metric_crs)
        pairs = gpd.sjoin(buf, cand[["geometry"]], how="inner", predicate="intersects")
        pairs = pairs[pairs.index < pairs["index_right"]]
        for a, b in zip(pairs.index, pairs["index_right"]):
            if P.at[a, "streets"] & P.at[b, "streets"]:
                union(a, b)
    P["group"] = [find(i) for i in range(len(P))]

    # legs of a group = edge ends at its nodes whose other end is outside the group
    gmap = dict(zip(P["nid"].astype("int64"), P["group"]))
    gu = em["u"].astype("int64").map(gmap)
    gv = em["v"].astype("int64").map(gmap)
    internal = (gu == gv) & gu.notna()
    ext = pd.concat([gu[~internal], gv[~internal]]).dropna().astype(int).value_counts()

    def agg_group(g):
        s = frozenset().union(*g["streets"])
        return pd.Series({"nodes": len(g), "node_ids": ";".join(str(x) for x in g["nid"]),
                          "streets_set": s, "n_streets": len(s),
                          "geometry": g.geometry.union_all().centroid if len(g) > 1 else g.geometry.iloc[0]})
    G = P.groupby("group").apply(agg_group, include_groups=False)
    G["legs"] = ext.reindex(G.index).fillna(0).astype(int)
    single = G["nodes"] == 1
    G.loc[single, "legs"] = P.set_index("group").loc[G.index[single], "legs"].values

    def label(r):
        if r.legs <= 1:
            return "dead end"
        if r.n_streets == 1:
            return "continuation"
        if r.legs == 2:
            return "name change"
        return f"{min(r.n_streets, 5)}{'+' if r.n_streets >= 5 else ''} streets"
    G["class"] = [label(r) for r in G.itertuples()]
    G["is_intersection"] = ~G["class"].isin(["dead end", "continuation", "name change"])
    G["streets"] = [" | ".join(sorted(s))[:250] for s in G["streets_set"]]
    G = gpd.GeoDataFrame(G.drop(columns="streets_set"), geometry="geometry", crs=metric_crs)

    # report area and zone from the location
    rep = gpd.read_file(cfg["area"]["report_boundary"]).to_crs(metric_crs).union_all()
    G[flag] = G.within(rep)
    G["zone"] = "outside zones"
    if zones_gdf is not None:
        j = gpd.sjoin(G[["geometry"]], zones_gdf, how="left", predicate="within")
        j = j[~j.index.duplicated()]
        G["zone"] = j["zone"].fillna("outside zones").values

    # 4. node betweenness (max of the merged nodes) and hotspots
    if ntab is not None and nmetric:
        mvals = ntab[nmetric]
        G["node_betweenness"] = [max((mvals.get(int(x), np.nan) for x in ids.split(";")), default=np.nan)
                                 for ids in G["node_ids"]]
        cut = G.loc[G[flag] & G["is_intersection"], "node_betweenness"].quantile(1 - top_share)
        G["hotspot"] = G["is_intersection"] & (G["n_streets"] >= 3) & (G["node_betweenness"] >= cut)
    else:
        prov.warn("intersections: no node betweenness available; hotspots skipped")
        G["node_betweenness"] = np.nan
        G["hotspot"] = False

    G = G.reset_index(drop=True)
    G.insert(0, "intersection_id", [f"X{i:06d}" for i in range(len(G))])
    inside = G[G[flag]]
    prov.stat("intersections", {
        "merge_radius_m": radius, "groups_merged": int((G["nodes"] > 1).sum()),
        "by_class": inside["class"].value_counts().to_dict(),
        "hotspots": int(inside["hotspot"].sum())})
    return G.to_crs(4326)


def summary_by_zone(G, flag):
    d = G[G[flag]]
    t = pd.crosstab(d["zone"], d["class"])
    order = ["dead end", "continuation", "name change", "2 streets", "3 streets", "4 streets", "5+ streets"]
    t = t.reindex(columns=[c for c in order if c in t.columns], fill_value=0)
    t["total_intersections"] = d[d["is_intersection"]].groupby("zone").size().reindex(t.index).fillna(0).astype(int)
    t["hotspots"] = d.groupby("zone")["hotspot"].sum().reindex(t.index).fillna(0).astype(int)
    return t.reset_index()

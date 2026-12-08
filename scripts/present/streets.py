"""Group edges into streets/corridors: by ref when present, otherwise by name."""
import numpy as np
import pandas as pd


def street_key(e):
    ref = e["ref"].fillna("").astype(str).str.strip() if "ref" in e else ""
    name = e["name"].fillna("").astype(str).str.strip() if "name" in e else ""
    return np.where(ref != "", ref, name)


def aggregate(e, cfg, flag):
    m, rk = cfg["inputs"]["metric"], cfg["inputs"]["rank"]
    s = cfg.get("streets") or {}
    d = e[e[flag]].copy() if s.get("report_area_only", True) else e.copy()
    d["street"] = street_key(d)
    d = d[d["street"] != ""]
    top_cut = d[m].quantile(1 - s.get("top_share", 0.01))
    d["is_top"] = d[m] >= top_cut
    d["w"] = d[m] * d["length_m"]
    g = d.groupby("street").agg(
        length_km=("length_m", lambda x: x.sum() / 1000),
        n_edges=("edge_id", "count"),
        btw_weighted=("w", "sum"),
        btw_max=(m, "max"),
        best_rank=(rk, "min"),
        top_edges=("is_top", "sum"),
        names=("name", lambda x: " / ".join(sorted({str(v) for v in x.dropna()})[:3])),
    ).reset_index()
    g["btw_length_weighted"] = g["btw_weighted"] / (g["length_km"] * 1000)
    g = g.drop(columns="btw_weighted")
    g = g[g["length_km"] * 1000 >= s.get("min_length_m", 500)]
    g["top_edge_share"] = g["top_edges"] / max(int(d["is_top"].sum()), 1)
    return g.sort_values("btw_length_weighted", ascending=False).reset_index(drop=True)


def aggregate_ways(e, cfg, flag):
    """One row per OSM way (osm_id): how much of its length is central.

    'central' = edges in the top share (streets.top_share, default 1%) by betweenness,
    measured inside the report area.
    """
    m = cfg["inputs"]["metric"]
    cls = cfg["inputs"]["class_field"]
    s = cfg.get("streets") or {}
    d = e[e[flag]].copy()
    cut = d[m].quantile(1 - s.get("top_share", 0.01))
    d["len_top"] = d["length_m"].where(d[m] >= cut, 0.0)
    d["w"] = d[m] * d["length_m"]
    first = lambda x: x.dropna().iloc[0] if x.notna().any() else None  # noqa: E731
    g = d.groupby("osm_id").agg(
        name=("name", first), ref=("ref", first), fclass=(cls, first),
        segments=("edge_id", "count"), length_m=("length_m", "sum"),
        length_central_m=("len_top", "sum"), btw_max=(m, "max"), w=("w", "sum"),
    ).reset_index()
    g["central_share"] = (g["length_central_m"] / g["length_m"]).round(4)
    g["btw_length_weighted"] = g["w"] / g["length_m"]
    g = g.drop(columns="w")
    return g.sort_values(["central_share", "btw_length_weighted"], ascending=False).reset_index(drop=True)

"""Gap statistics: where the network or the OSM data is thin.

Computed on edges inside the report area, by zone and by road class.
"""
import pandas as pd


def _share_missing(series):
    s = series.fillna("").astype(str).str.strip()
    return float((s == "").mean()) if len(s) else float("nan")


def gaps(e, zones_gdf, cfg, flag, prov):
    gc = cfg.get("gaps") or {}
    cls = cfg["inputs"]["class_field"]
    d = e[e[flag]].copy()
    attrs = [a for a in gc.get("attributes", ["name", "ref"]) if a in d.columns]
    attrs += [f"tag_{t}" for t in gc.get("tags", ["maxspeed", "surface", "lanes"]) if f"tag_{t}" in d.columns]
    rows = []

    def summarize(sub, level, key):
        r = {"level": level, "group": key, "edges": len(sub),
             "length_km": round(sub["length_m"].sum() / 1000, 2)}
        for a in attrs:
            r[f"missing_{a.replace('tag_', '')}"] = round(_share_missing(sub[a]), 4)
        if "restricted_access" in sub:
            r["restricted_access_share"] = round(float(sub["restricted_access"].fillna(False).mean()), 4)
        return r

    rows.append(summarize(d, "all", "report area"))
    for z, sub in d.groupby("zone"):
        rows.append(summarize(sub, "zone", z))
    for c, sub in d.groupby(cls):
        rows.append(summarize(sub, "class", c))
    t = pd.DataFrame(rows)

    # dead ends and intersection density from the edge list (degree of each junction)
    if gc.get("dead_ends", True) or gc.get("intersection_density", True):
        # degree from ALL edges (so the report-area edge is not mistaken for dead ends),
        # nodes counted where they touch a reported edge
        allends = pd.concat([e["u"], e["v"]])
        degree = allends.value_counts()
        ends = pd.concat([d[["u", "zone"]].rename(columns={"u": "n"}),
                          d[["v", "zone"]].rename(columns={"v": "n"})])
        deg = ends.groupby("n").agg(zone=("zone", "first"))
        deg["deg"] = degree.reindex(deg.index).values
        by = deg.groupby("zone").agg(nodes=("deg", "size"),
                                     dead_ends=("deg", lambda x: int((x == 1).sum())),
                                     intersections=("deg", lambda x: int((x >= 3).sum())))
        by["dead_end_share"] = (by["dead_ends"] / by["nodes"]).round(4)
        if zones_gdf is not None:
            area = zones_gdf.set_index("zone").geometry.area / 1e6
            by["area_km2"] = area.reindex(by.index).round(2)
            by["intersections_per_km2"] = (by["intersections"] / by["area_km2"]).round(2)
        t = t.merge(by.reset_index().rename(columns={"zone": "group"}).assign(level="zone"),
                    on=["level", "group"], how="left")
    prov.stat("gaps_rows", len(t))
    return t

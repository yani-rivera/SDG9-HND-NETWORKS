"""Write the delivered layers: one GeoPackage plus CSVs (utf-8-sig)."""
import os

import geopandas as gpd


def write(e, nodes, streets, gaps, ways, inter, inter_zone, report_geom, buffer_geom, cfg, out_dir, prov, metric_crs):
    ex = cfg.get("export") or {}
    aid = cfg["area"]["id"]
    gpkg = os.path.join(out_dir, f"network_{aid}.gpkg")
    if os.path.exists(gpkg):
        os.remove(gpkg)
    drop = [c for c in e.columns if c.startswith("_")]
    edges = e.drop(columns=drop)
    edges.to_file(gpkg, layer="edges", driver="GPKG")
    if nodes is not None:
        nodes.to_file(gpkg, layer="nodes", driver="GPKG")
    if inter is not None:
        inter.to_file(gpkg, layer="intersections", driver="GPKG")
    gpd.GeoDataFrame({"kind": ["metro"]}, geometry=[report_geom], crs=metric_crs).to_crs(4326) \
        .to_file(gpkg, layer="report_boundary", driver="GPKG")
    gpd.GeoDataFrame({"kind": ["buffer"]}, geometry=[buffer_geom], crs=metric_crs).to_crs(4326) \
        .to_file(gpkg, layer="analysis_boundary", driver="GPKG")
    prov.output(gpkg)

    enc = ex.get("csv_encoding", "utf-8-sig")
    if "bridge" in edges.columns:
        flag = ex.get("flag_column", "in_report_area")
        is_br = edges["bridge"].astype(str).str.strip().str.lower().isin(["1", "t", "true", "yes"])
        rk = cfg["inputs"]["rank"]
        cols = [c for c in ("edge_id", "osm_id", "name", "ref", cfg["inputs"]["class_field"], "length_m",
                            cfg["inputs"]["metric"], rk, "zone", flag) if c in edges.columns]
        br = edges.loc[is_br, cols].sort_values(rk)
        p = os.path.join(out_dir, f"bridges_{aid}.csv")
        br.to_csv(p, index=False, encoding=enc)
        prov.output(p)
        prov.stat("bridges", int(is_br.sum()))
    tables = [("edges", edges.drop(columns="geometry")), ("streets", streets), ("ways", ways), ("gaps", gaps)]
    if inter is not None:
        tables += [("intersections", inter.drop(columns="geometry")), ("intersections_by_zone", inter_zone)]
    for name, df in tables:
        p = os.path.join(out_dir, f"{name}_{aid}.csv")
        df.to_csv(p, index=False, encoding=enc)
        prov.output(p)

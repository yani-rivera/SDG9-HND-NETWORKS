"""Read the BASELINE_V2 network, build edge_id and the in_report_area flag, assign zones."""
import os

import geopandas as gpd
import pandas as pd

from config import edges_path, nodes_path


def read_boundary(path, to_crs):
    g = gpd.read_file(path)
    if g.crs is None:
        raise SystemExit(f"{path}: no CRS")
    return g.to_crs(to_crs).dissolve().geometry.iloc[0]


def load_edges(cfg, prov):
    path = edges_path(cfg)
    prov.input("edges_gpkg", path)
    prov.input("edges_csv", edges_path(cfg, "csv"))
    e = gpd.read_file(path)
    e = _complete_from_csv(e, edges_path(cfg, "csv"), prov)
    e = _apply_aliases(e, cfg, prov)
    for col in ("osm_id", "u", "v", "key"):
        if col not in e.columns:
            raise SystemExit(f"edges: column '{col}' missing in GPKG and CSV; cannot build edge_id "
                             f"(GPKG has: {list(e.columns)})")
    # ids as integers everywhere (the GPKG can store them as text); joins with OSM tags,
    # gates and the CSV depend on it
    for col in ("osm_id", "u", "v", "key"):
        num = pd.to_numeric(e[col], errors="coerce")
        bad = int(num.isna().sum())
        if bad:
            prov.warn(f"edges: {bad} non-numeric values in '{col}'")
        e[col] = num.astype("Int64")
    tmpl = cfg.get("export", {}).get("edge_id", "{osm_id}_{u}_{v}_{key}")
    e["edge_id"] = [tmpl.format(osm_id=a, u=b, v=c, key=d)
                    for a, b, c, d in zip(e["osm_id"], e["u"], e["v"], e["key"])]
    dup = int(e["edge_id"].duplicated().sum())
    if dup:
        prov.warn(f"edge_id: {dup} duplicates")
    prov.stat("edges", len(e))
    return e


DEFAULT_ALIASES = {"key": ["edge_key"]}


def _apply_aliases(e, cfg, prov):
    """Older pipeline versions name some columns differently (TGU 2025_05: 'edge_key' for 'key').

    inputs.column_aliases in the config adds or overrides: {standard_name: [other names]}.
    The standard name is used only if it is missing; the rename is recorded.
    """
    aliases = dict(DEFAULT_ALIASES)
    aliases.update((cfg.get("inputs") or {}).get("column_aliases") or {})
    for std, others in aliases.items():
        if std in e.columns:
            continue
        for o in ([others] if isinstance(others, str) else others):
            if o in e.columns:
                e = e.rename(columns={o: std})
                prov.warn(f"edges: column '{o}' used as '{std}'")
                break
    return e


def _complete_from_csv(e, csv_path, prov):
    """The BASELINE_V2 GPKG can lack columns the CSV has (e.g. 'key').

    Columns are copied from the CSV only if both files hold the same edges in the same order,
    checked on every column they share (osm_id, u, v, length...). Otherwise nothing is copied.
    """
    if not os.path.exists(csv_path):
        return e
    c = pd.read_csv(csv_path, encoding="utf-8-sig", low_memory=False)
    missing = [k for k in c.columns if k not in e.columns]
    if not missing:
        return e
    if len(c) != len(e):
        prov.warn(f"edges: CSV has {len(c)} rows, GPKG {len(e)}; columns {missing} not copied")
        return e
    shared = [k for k in ("osm_id", "u", "v", "length_m") if k in c.columns and k in e.columns]
    for k in shared:
        a, b = e[k].to_numpy(), c[k].to_numpy()
        same = (pd.Series(a).round(3).astype(str).values == pd.Series(b).round(3).astype(str).values) \
            if k == "length_m" else (pd.Series(a).astype(str).values == pd.Series(b).astype(str).values)
        if not same.all():
            prov.warn(f"edges: CSV and GPKG differ on '{k}'; columns {missing} not copied")
            return e
    if not shared:
        prov.warn(f"edges: no shared id columns to align CSV and GPKG; columns {missing} not copied")
        return e
    for k in missing:
        e[k] = c[k].values
    prov.stat("edges_columns_from_csv", missing)
    print(f"  added from CSV (aligned on {shared}): {missing}")
    return e


def load_nodes(cfg, prov):
    path = nodes_path(cfg)
    if not os.path.exists(path):
        prov.warn(f"nodes file not found: {path}")
        return None
    prov.input("nodes_gpkg", path)
    return gpd.read_file(path)


def flag_report_area(e, cfg, metric_crs, prov):
    a = cfg["area"]
    prov.input("report_boundary", a["report_boundary"])
    prov.input("analysis_boundary", a["analysis_boundary"])
    rep = read_boundary(a["report_boundary"], metric_crs)
    em = e.to_crs(metric_crs)
    # an edge is reported if its midpoint lies inside the metro boundary
    mid = em.geometry.interpolate(0.5, normalized=True)
    flag = cfg.get("export", {}).get("flag_column", "in_report_area")
    e[flag] = mid.within(rep).values
    prov.stat("edges_in_report_area", int(e[flag].sum()))
    return rep


def assign_zones(e, cfg, metric_crs, prov):
    """zones: {path, layer?, id_field, name_field, keep: [ids]} -> e['zone'] (name) or 'outside'."""
    z = cfg["area"].get("zones")
    e["zone"] = "outside zones"
    if not z:
        return None
    if not os.path.exists(z.get("path", "")):
        prov.warn(f"zones file not found: {z.get('path')}; zone statistics skipped")
        return None
    prov.input("zones", z["path"])
    zg = gpd.read_file(z["path"], layer=z.get("layer"))
    idf, nmf = z["id_field"], z["name_field"]
    missing = [f for f in (idf, nmf) if f not in zg.columns]
    if missing:
        prov.warn(f"zones: fields {missing} not in {z['path']} (has: {list(zg.columns)}); "
                  "zone statistics skipped")
        return None
    if z.get("keep"):
        zg = zg[zg[idf].astype(str).isin([str(k) for k in z["keep"]])]
    if zg.empty:
        prov.warn("zones: no features matched 'keep'; zone statistics skipped")
        return None
    zg = zg.to_crs(metric_crs).dissolve(by=nmf).reset_index()[[nmf, "geometry"]]
    zg = zg.rename(columns={nmf: "zone"})
    mid = gpd.GeoDataFrame(geometry=e.to_crs(metric_crs).geometry.interpolate(0.5, normalized=True),
                           crs=metric_crs)
    j = gpd.sjoin(mid, zg, how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]
    e["zone"] = j["zone"].fillna("outside zones").values
    prov.stat("zones", sorted(zg["zone"].tolist()))
    return zg

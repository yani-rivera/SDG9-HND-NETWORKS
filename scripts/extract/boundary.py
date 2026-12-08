"""Analysis polygon = report polygon + buffer (metres), saved in EPSG:4326 for osmium."""
import geopandas as gpd


def make_buffer(report_path, out_path, buffer_m, metric_crs, layer=None):
    g = gpd.read_file(report_path, layer=layer)
    if g.crs is None:
        raise SystemExit(f"{report_path}: no CRS")
    geom = g.to_crs(metric_crs).union_all().buffer(float(buffer_m))
    gpd.GeoDataFrame({"buffer_m": [float(buffer_m)]}, geometry=[geom], crs=metric_crs) \
        .to_crs(4326).to_file(out_path, driver="GeoJSON")
    return out_path


def single_feature_4326(path, out_path, layer=None):
    """osmium wants one (Multi)Polygon in lon/lat: dissolve and reproject if needed."""
    g = gpd.read_file(path, layer=layer)
    if g.crs is None:
        raise SystemExit(f"{path}: no CRS")
    if len(g) == 1 and g.crs.to_epsg() == 4326:
        return path
    gpd.GeoDataFrame(geometry=[g.to_crs(4326).union_all()], crs=4326).to_file(out_path, driver="GeoJSON")
    return out_path


def select_municipalities(adm2_path, layer, code_field, name_field, keep, report_out, members_out):
    """From the whole-country adm2 layer: keep the listed codes, save them (members) and
    their dissolved outline (report polygon), both in EPSG:4326."""
    g = gpd.read_file(adm2_path, layer=layer)
    if g.crs is None:
        raise SystemExit(f"{adm2_path}: no CRS")
    for f in (code_field, name_field):
        if f not in g.columns:
            raise SystemExit(f"adm2: field '{f}' not in {adm2_path} (has {list(g.columns)})")
    keep = [str(k) for k in keep]
    sel = g[g[code_field].astype(str).isin(keep)].to_crs(4326)
    missing = sorted(set(keep) - set(sel[code_field].astype(str)))
    if missing:
        raise SystemExit(f"adm2: codes not found: {missing}")
    sel[[code_field, name_field, "geometry"]].to_file(members_out, driver="GPKG", layer="municipalities")
    gpd.GeoDataFrame({"members": [", ".join(sel[name_field].astype(str))]},
                     geometry=[sel.union_all()], crs=4326).to_file(report_out, driver="GeoJSON")
    return sel[[code_field, name_field]].astype(str).values.tolist()

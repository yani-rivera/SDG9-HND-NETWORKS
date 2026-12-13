"""Soft terrain relief and feature names for the city circles (poster_cities.py).

Terrain: a hillshade from a local DEM (e.g. Copernicus GLO-30), reprojected to the poster's
metric CRS, cut to the city circle and drawn under the streets. Only slopes show: a flat
valley floor stays the colour of the paper, so the relief frames the city without tinting it.
The DEM's origin (name, url) is required and recorded, as for every local input.

Config, per city in poster_cities.yaml:
    terrain:
      dem: data/SPS/dem_SPS.tif        # one GeoTIFF, or a list of tiles: [tile1.tif, tile2.tif]
      origin: {name: ..., url: ..., obtained: ..., license: ...}
      strength: 0.45          # 0..1, how dark the shadows / bright the lights are
      azimuth_deg: 315        # light from the northwest
      altitude_deg: 40
      resolution_m: 30
      exaggeration: 1.5       # vertical exaggeration for the shading
    features:                 # names of natural features, quiet italic
      - {name: "Sierra del Merendón", lon: -88.10, lat: 15.52, rotation: 70, size: 1.0}
"""

import numpy as np
from matplotlib.colors import to_rgb


def _hillshade(z, res_m, azimuth_deg, altitude_deg, exaggeration):
    """Classic hillshade (0..1) and the value a flat cell gets."""
    dzdy, dzdx = np.gradient(z * exaggeration, res_m)
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.arctan2(-dzdx, dzdy)
    az = np.radians(360.0 - azimuth_deg + 90.0)
    alt = np.radians(altitude_deg)
    hs = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    return np.clip(hs, 0, 1), float(np.sin(alt))


def load_relief(tc, ctr, r, crs, prov, name):
    """RGBA relief image (rows north to south) and its extent around the centre (0, 0), or None."""
    import os
    import rasterio
    from rasterio.warp import reproject, Resampling
    from rasterio.transform import from_origin

    dems = tc.get("dem")
    dems = [dems] if isinstance(dems, str) else list(dems or [])   # one file or a list of tiles
    o = tc.get("origin") or {}
    if not (o.get("name") and o.get("url")):
        raise SystemExit(f"{name}: terrain.origin needs at least name and url (where the DEM came from)")
    missing = [d for d in dems if not os.path.exists(d)]
    if not dems or missing:
        prov.warn(f"{name}: terrain DEM not found: {missing or dems}; drawn without terrain")
        return None
    res = float(tc.get("resolution_m", 30))
    n = int(np.ceil(2 * r / res))
    dst = np.full((n, n), np.nan, dtype="float32")
    dst_tr = from_origin(ctr.x - r, ctr.y + r, res, res)
    for dem in dems:                                       # tiles side by side: each fills its part
        part = np.full((n, n), np.nan, dtype="float32")
        with rasterio.open(dem) as src:
            reproject(source=rasterio.band(src, 1), destination=part, dst_transform=dst_tr, dst_crs=crs,
                      src_nodata=src.nodata, dst_nodata=np.nan, resampling=Resampling.bilinear)
        dst = np.where(np.isnan(dst), part, dst)
    if np.all(np.isnan(dst)):
        prov.warn(f"{name}: the DEM does not cover this circle; drawn without terrain")
        return None
    z = np.where(np.isnan(dst), np.nanmin(dst), dst)
    hs, flat = _hillshade(z, res, float(tc.get("azimuth_deg", 315)), float(tc.get("altitude_deg", 40)),
                          float(tc.get("exaggeration", 1.5)))
    from prov import sha256
    prov.inputs["terrain_dem"] = {"paths": dems, "sha256": [sha256(d) for d in dems], "origin": o}
    prov.stat("terrain_height_range_m", [round(float(np.nanmin(dst)), 1), round(float(np.nanmax(dst)), 1)])
    return hs, flat, (-r, r, -r, r)


def relief_rgba(hs, flat, bg, ink, strength):
    """Shadows and lights relative to flat ground: flat = transparent, so only slopes show.
    Light paper: shadows in ink, lights in white. Dark paper: shadows in black, lights in ink."""
    dark = sum(to_rgb(bg)) / 3 < 0.5
    d = hs - flat                                          # < 0 shadow, > 0 light
    shadow_col = np.array((0.0, 0.0, 0.0) if dark else to_rgb(ink))
    light_col = np.array(to_rgb(ink) if dark else (1.0, 1.0, 1.0))
    rgba = np.zeros(hs.shape + (4,))
    sh = d < 0
    rgba[sh, :3] = shadow_col
    rgba[~sh, :3] = light_col
    scale = max(flat, 1 - flat)
    amt = np.clip(np.abs(d) / scale, 0, 1)
    rgba[..., 3] = float(strength) * amt * np.where(sh, 1.0, 0.6 if dark else 0.8)
    return rgba


def draw(ax, relief, bg, ink, strength, r):
    """Relief image under everything, clipped to the circle."""
    import matplotlib.pyplot as plt
    hs, flat, extent = relief
    im = ax.imshow(relief_rgba(hs, flat, bg, ink, strength), extent=extent, origin="upper",
                   interpolation="bilinear", zorder=-1)
    im.set_clip_path(plt.Circle((0, 0), r, transform=ax.transData))


def feature_points(features, ctr, crs):
    """[(x, y, item)] around the centre (0, 0) for the feature names."""
    import geopandas as gpd
    from shapely.geometry import Point
    out = []
    for f in features or []:
        p = gpd.GeoSeries([Point(float(f["lon"]), float(f["lat"]))], crs=4326).to_crs(crs).iloc[0]
        out.append((p.x - ctr.x, p.y - ctr.y, f))
    return out


def draw_features(ax, pts, muted, bg, ns, spaced):
    """Quiet, letter-spaced italic names (mountains, rivers, the sea)."""
    import matplotlib.patheffects as pe
    for x, y, f in pts:
        ax.text(x, y, spaced(str(f["name"])), ha="center", va="center", color=f.get("color", muted),
                fontsize=ns * 0.42 * float(f.get("size", 1.0)), style="italic",
                rotation=float(f.get("rotation", 0)), zorder=3,
                path_effects=[pe.withStroke(linewidth=3, foreground=bg)])

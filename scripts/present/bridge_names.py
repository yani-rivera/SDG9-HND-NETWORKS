"""Bridge names: give each physical bridge its own name, not the name of the street that runs over it.

In OpenStreetMap a bridge is usually a short piece of a road tagged bridge=yes, and its `name` is the
street's name (so routing and search keep working). The bridge's own name, when mapped, is in
`bridge:name`. This module picks one name per physical bridge, in this order:

  1. correction  - a row in the city's corrections CSV whose osm_id is one of the bridge's pieces
                   (local knowledge; every row must say where the name comes from)
  2. bridge:name - the OSM tag, when the network kept it
  3. osm_name    - the piece's name/ref, when it already reads as a bridge ("Puente ...", see prefixes)
  4. fallback    - "Bridge on {street}" (config), so a street name is never passed off as a bridge name
  5. unnamed     - "Unnamed bridge"

Then, for bridges still on rule 4 or 5 that cross water (bridges.classify_crossings), water_names()
gives a descriptive label from the street and the water below (see water_label in DEFAULTS):
  6. aka         - "Avenida X sobre Río Y". It does not start with "Puente", so it never reads as
                   the bridge's own name. When the water has no name, its OSM type with an article
                   ("sobre una quebrada"); when there is no street, "Puente sin nombre sobre ...".
                   Marked name_source = aka (charts draw these in italics), and never written to
                   OpenStreetMap.

For the same bridges when they do NOT cross water, road_names() names the street that passes
underneath, from the network's own non-bridge edges (see road_label in DEFAULTS):
  7. aka         - "Avenida X sobre Bulevar Y", or "Puente sin nombre sobre Bulevar Y". Only a
                   street that truly crosses the bridge in plan view counts (not the approach
                   ramps that touch its ends). When nothing named crosses it, the label stays.

When the bridge piece itself has no street name (mappers often tag only bridge=yes on the split
piece), approach_streets() takes it from the roads touching the bridge's ends: one name when they
agree, "Calle A / Calle B" when the bridge joins two streets, none when more than two. It goes to street_inferred (street_from = approach); osm_name stays what OSM had.

A street value that is only a road ref number (e.g. "2822", see street_not_name) is not a street
name: it is kept in osm_name for the record but never used in a label.

Every bridge records which rule named it (name_source), and the OSM name it carried (osm_name), so the
output says honestly which names are the author's and which are OpenStreetMap's.

Corrections CSV (utf-8 or utf-8-sig), one row per OSM way:
    osm_id,osm_name,corrected_name,source,note
osm_id, corrected_name and source are required; osm_name and note are for the reader.
Accents and Ñ are kept exactly as written.
"""
import os
import re

import pandas as pd

DEFAULTS = {
    "corrections": None,
    "bridge_name_fields": ["bridge:name", "bridge_name"],
    "prefixes": ["Puente", "Paso a desnivel", "Paso elevado", "Paso superior", "Viaducto", "Pasarela"],
    "fallback": "Bridge on {street}",
    "unnamed": "Unnamed bridge",
    # descriptive labels for unnamed bridges over water; false turns them off
    "water_label": "{street} sobre {water}",
    "water_label_no_street": "Puente sin nombre sobre {water}",
    "water_name_fields": ["name"],                      # name columns of the water layer (OSM: name)
    "water_type_field": "waterway",                     # used when the water has no name
    "water_types": {"river": "un río", "stream": "una quebrada", "canal": "un canal",
                    "drain": "un drenaje", "ditch": "una zanja", "riverbank": "un río",
                    "water": "un cuerpo de agua"},
    "water_type_other": "un cuerpo de agua",
    # descriptive labels for unnamed bridges over a street; false turns them off
    "road_label": "{street} sobre {road}",
    "road_label_no_street": "Puente sin nombre sobre {road}",
    "road_name_fields": ["key", "name", "ref"],         # name columns of the network edges, in order
    # street values that are not street names (regex, full match): bare road ref numbers
    "street_not_name": [r"\d+"],
}
SOURCES = ("correction", "bridge:name", "osm_name", "aka", "fallback", "unnamed")


def settings(names_cfg):
    s = dict(DEFAULTS)
    s.update({k: v for k, v in (names_cfg or {}).items() if v is not None})
    return s


def way_ids(v):
    """All OSM way ids in a cell: '123', 123, 123.0, '[123, 456]', '123;456' -> ['123', '456']."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return []
    if isinstance(v, (list, tuple, set)):
        return [i for x in v for i in way_ids(x)]
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.findall(r"\d+", str(v))


def _text(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


def load_corrections(path, prov=None):
    """{osm_id: (corrected_name, source)} from the city's corrections CSV; {} when no path is set."""
    if not path:
        return {}
    if not os.path.exists(path):
        raise SystemExit(f"bridges.names.corrections not found: {path} (run from the project root)")
    t = pd.read_csv(path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    t.columns = [c.strip() for c in t.columns]
    review = "corrected_name" not in t.columns and "proposed_name" in t.columns
    name_col = "proposed_name" if review else "corrected_name"
    miss = [c for c in ("osm_id", name_col, "source") if c not in t.columns]
    if miss:
        raise SystemExit(f"{path}: missing columns {miss} (need osm_id, corrected_name, source; "
                         "or a review table with osm_id, proposed_name, source)")
    out = {}
    for i, r in t.iterrows():
        ids, name, src = way_ids(r["osm_id"]), r[name_col].strip(), r["source"].strip()
        if review and not name:
            continue                                     # review row not filled in yet
        if not ids and not name:
            continue                                     # blank line
        if not ids or (len(ids) != 1 and not review) or not name or not src:
            raise SystemExit(f"{path} row {i + 2}: needs one osm_id, a {name_col} and a source")
        for wid in ids:                                  # review rows list every piece of a bridge
            if wid in out and out[wid][0] != name:
                raise SystemExit(f"{path}: osm_id {wid} has two different names "
                                 f"({out[wid][0]!r}, {name!r})")
            out[wid] = (name, src)
    if prov is not None:
        prov.input("bridge_name_corrections", path)
        prov.stat("bridge_name_corrections_rows", len(out))
    return out


def street_label(street, s):
    """The street as usable in a label, or '' when it is only a ref number (street_not_name)."""
    street = _text(street)
    if any(re.fullmatch(p, street) for p in (s.get("street_not_name") or [])):
        return ""
    return street


def _street(table, idx, s):
    """The street for a descriptive label: OSM's own, else the one inferred from the approaches."""
    st = street_label(table.at[idx, "osm_name"], s) if "osm_name" in table else ""
    if not st and "street_inferred" in table:
        st = street_label(table.at[idx, "street_inferred"], s)
    return st


def reads_as_bridge(name, prefixes):
    n = name.casefold()
    return any(n.startswith(p.casefold()) for p in prefixes)


def label_groups(pieces, agg, names_cfg=None, prov=None):
    """pieces: bridge pieces with bridge_id, key (the street name/ref), osm_id and, if kept, bridge:name.
    agg: one row per bridge_id. Adds name_resolved, name_source, name_note and osm_name to agg."""
    s = settings(names_cfg)
    corr = load_corrections(s["corrections"], prov)
    fields = [f for f in s["bridge_name_fields"] if f in pieces.columns]
    if prov is not None and not fields:
        prov.warn("bridges: no bridge:name column in the network, so OSM bridge names cannot be used "
                  "(keep the tag in BASELINE_V2 to use them); corrections and 'Puente ...' names still apply")
    used = set()
    rows = {}
    for bid, sub in pieces.groupby("bridge_id", sort=False):
        ids = sorted({i for v in (sub["osm_id"] if "osm_id" in sub else []) for i in way_ids(v)})
        street = next((_text(k) for k in sub["key"] if _text(k)), "")
        hit = [corr[i] for i in ids if i in corr]
        names = {n for n, _ in hit}
        if hit:
            used.update(i for i in ids if i in corr)
            name, src, note = hit[0][0], "correction", hit[0][1]
            if len(names) > 1 and prov is not None:
                prov.warn(f"bridges: pieces of one bridge ({';'.join(ids)}) have different corrections "
                          f"{sorted(names)}; used {name!r}")
        else:
            tag = next((_text(v) for f in fields for v in sub[f] if _text(v)), "")
            if tag:
                name, src, note = tag, "bridge:name", ""
            elif street and reads_as_bridge(street, s["prefixes"]):
                name, src, note = street, "osm_name", ""
            elif street_label(street, s):
                name, src, note = s["fallback"].format(street=street), "fallback", ""
            else:
                name, src, note = s["unnamed"], "unnamed", ""
        rows[bid] = (name, src, note, street)
    agg = agg.copy()
    m = agg["bridge_id"].map(rows)
    agg["name_resolved"] = m.map(lambda r: r[0])
    agg["name_source"] = m.map(lambda r: r[1])
    agg["name_note"] = m.map(lambda r: r[2])
    agg["osm_name"] = m.map(lambda r: r[3])
    if prov is not None:
        counts = agg["name_source"].value_counts().to_dict()
        prov.stat("bridge_names_by_source", {k: int(counts.get(k, 0)) for k in SOURCES})
        unused = sorted(set(corr) - used)
        if unused:
            prov.warn(f"bridges: {len(unused)} name correction(s) match no bridge in this network: "
                      + ", ".join(unused) + " (wrong osm_id, a footbridge left out by the network, "
                      "or outside the area)")
    return agg


def water_names(pieces, table, water, names_cfg=None, tol_m=150.0, prov=None):
    """'aka' labels for bridges that crossed water but had no name of their own (rule 4 or 5).
    water: [(kind, GeoDataFrame in the pieces' CRS)] from bridges.load_water. The nearest water
    feature within tol_m of any piece of the bridge is used; a named one is preferred to a closer
    unnamed one. Adds water_name and water_name_from (name | type | none) to the table."""
    s = settings(names_cfg)
    table = table.copy()
    table["water_name"] = ""
    table["water_name_from"] = ""
    if not s.get("water_label") or not water or "crosses" not in table:
        return table
    from shapely import STRtree
    cands = []                                          # (geometry, name, type word)
    for _, g in water:
        nf = [f for f in s["water_name_fields"] if f in g.columns]
        tf = s["water_type_field"] if s["water_type_field"] in g.columns else None
        for i, geom in enumerate(g.geometry.values):
            if geom is None or geom.is_empty:
                continue
            nm = next((_text(g[f].iat[i]) for f in nf if _text(g[f].iat[i])), "")
            tp = _text(g[tf].iat[i]) if tf else ""
            cands.append((geom, nm, s["water_types"].get(tp, s["water_type_other"])))
    if not cands:
        return table
    tree = STRtree([c[0] for c in cands])
    todo = table["name_source"].isin(["fallback", "unnamed"]) & (table["crosses"] == "water")
    changed = 0
    no_water = []                                       # crossed water, but none within tol_m
    for idx in table.index[todo]:
        bid = table.at[idx, "bridge_id"]
        geoms = pieces.loc[pieces["bridge_id"] == bid].geometry.values
        best = None                                     # (has no name, distance, name, type)
        for pg in geoms:
            for j in tree.query(pg, predicate="dwithin", distance=tol_m):
                geom, nm, tp = cands[j]
                key = (nm == "", pg.distance(geom), nm, tp)
                if best is None or key < best:
                    best = key
        if best is None:
            table.at[idx, "water_name_from"] = "none"
            no_water.append(str(bid))
            continue
        water_txt, src = (best[2], "name") if best[2] else (best[3], "type")
        street = _street(table, idx, s)
        pat = s["water_label"] if street else s["water_label_no_street"]
        table.at[idx, "name_resolved"] = pat.format(street=street, water=water_txt).strip()
        table.at[idx, "name_source"] = "aka"
        table.at[idx, "water_name"] = water_txt
        table.at[idx, "water_name_from"] = src
        changed += 1
    if prov is not None:
        prov.stat("bridge_names_aka", int(changed))
        if no_water:
            prov.warn(f"bridges: {len(no_water)} bridge(s) cross water but no water feature lies within "
                      f"{tol_m:.0f} m, so they keep their fallback/unnamed label (bridge_id: "
                      + ", ".join(no_water) + ")")
        counts = table["name_source"].value_counts().to_dict()
        prov.stat("bridge_names_by_source", {k: int(counts.get(k, 0)) for k in SOURCES})
    return table


def road_names(pieces, table, roads, names_cfg=None, prov=None):
    """Descriptive labels for bridges with no name of their own (rule 4 or 5) that do not cross
    water: the street passing underneath. roads: the network's non-bridge edges (GeoDataFrame in
    the pieces' CRS) with a name column (road_name_fields, first non-empty wins) and, if present,
    osm_id. A road counts only if it crosses a piece of the bridge in plan view (shapely 'crosses':
    the approach ramps, which only touch the ends, never count), is not the bridge's own street,
    and has a usable name (not a bare ref number). Adds road_name and road_name_from
    (name | none) to the table."""
    s = settings(names_cfg)
    table = table.copy()
    table["road_name"] = ""
    table["road_name_from"] = ""
    if not s.get("road_label") or roads is None or len(roads) == 0 or "crosses" not in table:
        return table
    from shapely import STRtree
    nf = [f for f in s["road_name_fields"] if f in roads.columns]
    if not nf:
        if prov is not None:
            prov.warn("bridges: road edges have none of the name columns "
                      f"{s['road_name_fields']}, so bridges over streets keep their label")
        return table
    geoms = roads.geometry.values
    rnames = [next((street_label(roads[f].iat[i], s) for f in nf if street_label(roads[f].iat[i], s)), "")
              for i in range(len(roads))]
    rids = ([set(way_ids(v)) for v in roads["osm_id"]] if "osm_id" in roads.columns
            else [set() for _ in range(len(roads))])
    tree = STRtree(geoms)
    todo = table["name_source"].isin(["fallback", "unnamed"]) & (table["crosses"] != "water")
    changed, none = 0, []
    for idx in table.index[todo]:
        bid = table.at[idx, "bridge_id"]
        sub = pieces.loc[pieces["bridge_id"] == bid]
        own_ids = {i for v in (sub["osm_id"] if "osm_id" in sub else []) for i in way_ids(v)}
        street = _street(table, idx, s)
        best = None                                     # (distance of crossing to bridge middle, name)
        for pg in sub.geometry.values:
            if pg is None or pg.is_empty:
                continue
            mid = pg.interpolate(0.5, normalized=True)
            for j in tree.query(pg, predicate="crosses"):
                nm = rnames[j]
                if not nm or nm.casefold() == street.casefold() or (rids[j] & own_ids):
                    continue
                key = (geoms[j].distance(mid), nm)
                if best is None or key < best:
                    best = key
        if best is None:
            table.at[idx, "road_name_from"] = "none"
            none.append(str(bid))
            continue
        pat = s["road_label"] if street else s["road_label_no_street"]
        table.at[idx, "name_resolved"] = pat.format(street=street, road=best[1]).strip()
        table.at[idx, "name_source"] = "aka"
        table.at[idx, "road_name"] = best[1]
        table.at[idx, "road_name_from"] = "name"
        changed += 1
    if prov is not None:
        prov.stat("bridge_names_aka_road", int(changed))
        if none:
            prov.warn(f"bridges: {len(none)} bridge(s) not over water have no named street crossing "
                      "underneath, so they keep their fallback/unnamed label (bridge_id: "
                      + ", ".join(none) + ")")
        counts = table["name_source"].value_counts().to_dict()
        prov.stat("bridge_names_by_source", {k: int(counts.get(k, 0)) for k in SOURCES})
    return table


def approach_streets(pieces, table, roads, names_cfg=None, tol_m=1.0, prov=None):
    """For bridges whose own pieces carry no usable street name: the name of the roads touching the
    bridge's two ends (the approaches): one name when they agree, "A / B" for a bridge between two
    streets; more than two names are left alone. Run before water_names / road_names.
    roads: the network's non-bridge edges, as for road_names. Adds street_inferred and street_from
    (osm | approach | none); osm_name is not changed."""
    s = settings(names_cfg)
    table = table.copy()
    table["street_inferred"] = ""
    table["street_from"] = [("osm" if street_label(v, s) else "none")
                            for v in (table["osm_name"] if "osm_name" in table else [""] * len(table))]
    if roads is None or len(roads) == 0:
        return table
    from shapely import STRtree
    from shapely.geometry import MultiPoint
    from shapely.ops import linemerge, unary_union
    nf = [f for f in s["road_name_fields"] if f in roads.columns]
    if not nf:
        return table
    geoms = roads.geometry.values
    rnames = [next((street_label(roads[f].iat[i], s) for f in nf if street_label(roads[f].iat[i], s)), "")
              for i in range(len(roads))]
    rids = ([set(way_ids(v)) for v in roads["osm_id"]] if "osm_id" in roads.columns
            else [set() for _ in range(len(roads))])
    tree = STRtree(geoms)
    filled, split = 0, []
    for idx in table.index[table["street_from"] == "none"]:
        bid = table.at[idx, "bridge_id"]
        sub = pieces.loc[pieces["bridge_id"] == bid]
        lines = [g for g in sub.geometry.values if g is not None and not g.is_empty]
        if not lines:
            continue
        own_ids = {i for v in (sub["osm_id"] if "osm_id" in sub else []) for i in way_ids(v)}
        u = unary_union(lines)
        merged = linemerge(u) if u.geom_type == "MultiLineString" else u
        ends = merged.boundary                          # the bridge's free ends
        if ends.is_empty:
            continue
        pts = list(ends.geoms) if hasattr(ends, "geoms") else [ends]
        found = set()
        for pt in pts:
            for j in tree.query(pt, predicate="dwithin", distance=tol_m):
                if rnames[j] and not (rids[j] & own_ids):
                    found.add(rnames[j])
        if len(found) in (1, 2):                         # two: a bridge between two streets
            st = " / ".join(sorted(found))
            table.at[idx, "street_inferred"] = st
            table.at[idx, "street_from"] = "approach"
            if table.at[idx, "name_source"] == "unnamed":   # now known to be on a street
                table.at[idx, "name_resolved"] = s["fallback"].format(street=st)
                table.at[idx, "name_source"] = "fallback"
            filled += 1
        elif len(found) > 2:
            split.append(str(bid))
    if prov is not None:
        prov.stat("bridge_streets_from_approach", int(filled))
        if split:
            prov.warn(f"bridges: {len(split)} unnamed bridge(s) touch more than two differently named "
                      "streets, so no street was inferred (bridge_id: " + ", ".join(split) + ")")
    return table


REVIEW_USER_COLS = ["proposed_name", "source", "note"]


def write_review(pieces, table, path, city_field="zone", prov=None):
    """The provisional names table: one row per bridge, for a person who knows the place to check
    or fill in. Columns: osm_id (every piece, ';'), city, street (on the bridge) and street_from,
    crossing (what is under it) and crossing_type, label_now, name_source, then proposed_name,
    source and note for the reviewer. Written utf-8-sig. Rows are matched to an existing table by
    osm_id, so names already filled in are kept on every run; rows whose bridge is no longer in the
    network are kept too, marked in_run = no. Filled rows can be read back as corrections: point
    bridges.names.corrections at this file. Bridges without a name of their own come first, then
    by betweenness when the table has btw_length_weighted."""
    s = settings(None)
    ids = {bid: ";".join(sorted({i for v in sub["osm_id"] for i in way_ids(v)}))
           for bid, sub in pieces.groupby("bridge_id", sort=False)} if "osm_id" in pieces else {}
    col = lambda c: table[c] if c in table else pd.Series([""] * len(table), index=table.index)
    street = [street_label(a, s) or street_label(b, s) for a, b in zip(col("osm_name"), col("street_inferred"))]
    crosses = col("crosses").astype(str)
    crossing = [w if c == "water" else r for c, w, r in zip(crosses, col("water_name"), col("road_name"))]
    new = pd.DataFrame({
        "osm_id": table["bridge_id"].map(ids).fillna(""),
        "city": col(city_field).fillna("").astype(str),
        "street": street,
        "street_from": col("street_from").replace("", "osm"),
        "crossing": crossing,
        "crossing_type": crosses,
        "label_now": col("name_resolved"),
        "name_source": col("name_source"),
        "in_run": "yes",
    })
    new["_own"] = ~new["name_source"].isin(["correction", "bridge:name", "osm_name"])
    new["_btw"] = pd.to_numeric(col("btw_length_weighted"), errors="coerce").fillna(0).values
    new = new.sort_values(["_own", "_btw"], ascending=[False, False]).drop(columns=["_own", "_btw"])
    for c in REVIEW_USER_COLS:
        new[c] = ""
    if os.path.exists(path):                             # keep what the reviewer already wrote
        old = pd.read_csv(path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
        if "osm_id" in old:
            old = old.set_index("osm_id")
            for c in REVIEW_USER_COLS:
                if c in old:
                    m = new["osm_id"].map(old[c]).fillna("")
                    new[c] = m.where(m != "", new[c])
            gone = old.loc[[i for i in old.index if i not in set(new["osm_id"])]].reset_index()
            if len(gone):
                gone["in_run"] = "no"
                new = pd.concat([new, gone], ignore_index=True).fillna("")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    new.to_csv(path, index=False, encoding="utf-8-sig")
    if prov is not None:
        prov.output(path)
        prov.stat("bridge_review_rows", int(len(new)))
        prov.stat("bridge_review_filled", int((new["proposed_name"].astype(str).str.strip() != "").sum()))
    return new

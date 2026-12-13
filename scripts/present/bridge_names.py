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
}
SOURCES = ("correction", "bridge:name", "osm_name", "fallback", "unnamed")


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
    miss = [c for c in ("osm_id", "corrected_name", "source") if c not in t.columns]
    if miss:
        raise SystemExit(f"{path}: missing columns {miss} (need osm_id, corrected_name, source)")
    out = {}
    for i, r in t.iterrows():
        ids, name, src = way_ids(r["osm_id"]), r["corrected_name"].strip(), r["source"].strip()
        if not ids and not name:
            continue                                     # blank line
        if len(ids) != 1 or not name or not src:
            raise SystemExit(f"{path} row {i + 2}: needs one osm_id, a corrected_name and a source")
        if ids[0] in out and out[ids[0]][0] != name:
            raise SystemExit(f"{path}: osm_id {ids[0]} has two different names "
                             f"({out[ids[0]][0]!r}, {name!r})")
        out[ids[0]] = (name, src)
    if prov is not None:
        prov.input("bridge_name_corrections", path)
        prov.stat("bridge_name_corrections_rows", len(out))
    return out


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
            elif street:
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

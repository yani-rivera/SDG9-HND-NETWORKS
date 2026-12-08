"""Pull OSM tags BASELINE_V2 did not keep (maxspeed, surface, lanes, access...) by osm_id.

Pure standard library: streams the clipped .osm XML, so it works on any platform.
Gate nodes (barrier=gate etc.) are matched to edges through their u/v junctions and
through the nodes inside each way.
"""
import csv
import os
import xml.etree.ElementTree as ET

import pandas as pd


def read_osm_tags(path, way_ids, way_tags, node_filter):
    """Stream the .osm once. node_filter: {key: [values]} (empty list = any value).

    Memory stays flat: each element is cleared after use and the root is emptied as we go.
    Nodes without children (most of them) are skipped without looking for tags.
    """
    way_ids = set(int(w) for w in way_ids if w is not None and w == w)
    ways, gate_nodes, way_nodes = {}, set(), {}
    ctx = ET.iterparse(path, events=("start", "end"))
    _, root = next(ctx)
    for ev, el in ctx:
        if ev != "end":
            continue
        tag = el.tag
        if tag == "node":
            if node_filter and len(el):
                for t in el.iter("tag"):
                    vals = node_filter.get(t.get("k"))
                    if vals is not None and (not vals or t.get("v") in vals):
                        gate_nodes.add(int(el.get("id")))
                        break
            root.clear()
        elif tag == "way":
            wid = int(el.get("id"))
            if wid in way_ids:
                tags = {t.get("k"): t.get("v") for t in el.iter("tag")}
                ways[wid] = {k: tags.get(k) for k in way_tags}
                way_nodes[wid] = [int(n.get("ref")) for n in el.iter("nd")]
            root.clear()
        elif tag == "relation":
            root.clear()
    return ways, gate_nodes, way_nodes


def enrich(e, cfg, out_dir, prov):
    en = cfg.get("enrich") or {}
    src = en.get("source_osm")
    if not src or not os.path.exists(src):
        prov.warn(f"enrich: source_osm not found ({src}); tag statistics skipped")
        return e
    prov.input("source_osm", src)
    way_tags = en.get("way_tags", ["maxspeed", "surface", "lanes", "access"])
    # only barriers that actually close a street; barrier=kerb, bollard etc. are left out
    node_filter = en.get("node_filter", {"barrier": ["gate", "lift_gate", "swing_gate",
                                                     "sliding_gate", "entrance"]})
    print(f"  reading tags from {src} ...")
    ways, gates, way_nodes = read_osm_tags(src, e["osm_id"].unique(), way_tags, node_filter)

    out = os.path.join(out_dir, en.get("output", "way_tags.csv"))
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["osm_id"] + way_tags + ["has_gate_node"])
        for wid, tags in ways.items():
            w.writerow([wid] + [tags.get(k) or "" for k in way_tags]
                       + [int(any(n in gates for n in way_nodes.get(wid, [])))])
    prov.output(out)

    t = pd.DataFrame.from_dict(ways, orient="index")
    t.index.name = "osm_id"
    t = t.add_prefix("tag_").reset_index()
    t["osm_id"] = t["osm_id"].astype("Int64")
    t["way_has_gate"] = t["osm_id"].map(lambda w: any(n in gates for n in way_nodes.get(w, [])))
    e = e.merge(t, on="osm_id", how="left")
    e["edge_touches_gate"] = e["u"].isin(gates) | e["v"].isin(gates) | e["way_has_gate"].fillna(False)
    acc = e.get("tag_access")
    restricted = acc.isin(["private", "no", "customers", "destination"]) if acc is not None else False
    e["restricted_access"] = restricted | e["edge_touches_gate"]
    prov.stat("ways_with_tags", len(ways))
    prov.stat("gate_nodes", len(gates))
    return e

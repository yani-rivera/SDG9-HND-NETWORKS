#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
===============================================================================
SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2
===============================================================================

Purpose
-------
Build a research-ready city-wide street-network baseline from real OSM XML
topology and compute structural network centrality metrics for nodes and edges.

This version is designed for a Zenodo-style baseline release.

It intentionally DOES NOT compute corridor/accessibility route usage and DOES NOT
join route_count from destination-specific routing outputs. For that, keep using
the earlier corridor/network comparison workflow.

Input
-----
A real .osm XML file, typically converted from an .osm.pbf extract using osmium:

    osmium cat tegucigalpa_2025_05.osm.pbf -o tegucigalpa_2025_05.osm

Why XML?
--------
This script uses real OSM node IDs and way references. A GeoPackage export often
flattens OSM topology into geometries; this script avoids geometric snapping and
uses OSM's native identity-based topology.

Outputs
-------
output_dir/
    osm_nodes_<LABEL>.csv
    osm_nodes_<LABEL>.gpkg
    osm_edges_<LABEL>.csv
    osm_edges_<LABEL>.gpkg
    network_summary_<LABEL>.csv
    network_metadata_<LABEL>.json
    top100_nodes_<LABEL>.csv
    top100_edges_<LABEL>.csv
    processing_log_<LABEL>.txt

Node metrics
------------
- osm_degree: number of distinct OSM ways referencing the node
- graph_degree: graph degree within the largest connected component
- degree_centrality
- closeness_centrality
- node_betweenness_centrality
- pagerank, optional
- eigenvector_centrality, optional

Edge metrics
------------
- length_m
- edge_betweenness_centrality
- edge_betweenness_rank

Betweenness at city scale
-------------------------
Exact betweenness may be slow for large city networks. This script defaults to
sampled/approximate betweenness using NetworkX's k parameter. Increase the sample
size for more precision. Use a value >= node count for exact computation.

Recommended example
-------------------
python SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2.py \
    --osm_xml ./data/tegucigalpa_2025_05.osm \
    --output_dir ./output \
    --label TGU_2025_05 \
    --city "Tegucigalpa" \
    --country "Honduras" \
    --osm_snapshot_date "2025-05" \
    --source_format ".osm.pbf converted to .osm XML" \
    --node_betweenness_sample 500 \
    --edge_betweenness_sample 500 \
    --calculate_pagerank true \
    --calculate_eigenvector false

Excluding ways
--------------
--exclude_ways takes a CSV (utf-8 or utf-8-sig) of OSM way ids to leave out of the graph,
with columns osm_id, reason, source (required) and note (optional): for example a footbridge
that OpenStreetMap tags as a road in the snapshot used. Every row must say why and on what
evidence. Excluded ways are counted, listed in network_metadata_<LABEL>.json with their
reason and source, and any listed id not found in the XML is reported (usually: already fixed
in OpenStreetMap, so the row can go).

Version
-------
PIPELINE_VERSION : SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2
SCRIPT_VERSION   : 2.1  (2.1: --exclude_ways)
===============================================================================
"""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import sys
import time
import traceback
import xml.etree.ElementTree as ET

from collections import Counter
from datetime import datetime
from pathlib import Path

import networkx as nx


PIPELINE_VERSION = "SDG11_TRNSPT_PKG_OSM_NETWORK_BASELINE_V2"
SCRIPT_VERSION = "2.1"

DEFAULT_SAMPLE_SIZE = 500
DEFAULT_TOP_N = 100


# =============================================================================
# LOGGING
# =============================================================================

class TeeLogger:
    """Write console output to terminal and a processing log file."""

    def __init__(self, log_path):
        self.terminal = sys.stdout
        self.log = open(log_path, "w", encoding="utf-8")

    def write(self, message):
        self.terminal.write(message)
        self.log.write(message)

    def flush(self):
        self.terminal.flush()
        self.log.flush()

    def close(self):
        self.log.close()


# =============================================================================
# ARGUMENTS
# =============================================================================

def str_to_bool(value):
    if isinstance(value, bool):
        return value
    value = str(value).strip().lower()
    if value in {"true", "1", "yes", "y"}:
        return True
    if value in {"false", "0", "no", "n"}:
        return False
    raise argparse.ArgumentTypeError("Boolean value expected: true/false")


def parse_arguments():
    parser = argparse.ArgumentParser(
        description=(
            "Build a city-wide road-network baseline from real OSM XML topology "
            "and compute node and edge centrality metrics."
        )
    )

    parser.add_argument("--osm_xml", required=True, help="Path to .osm XML input.")
    parser.add_argument("--output_dir", required=True, help="Output directory.")
    parser.add_argument("--label", default="TGU_2025_05", help="Label used in output filenames.")

    parser.add_argument("--city", default="Tegucigalpa", help="City name for metadata.")
    parser.add_argument("--country", default="Honduras", help="Country name for metadata.")
    parser.add_argument("--osm_snapshot_date", default="2025-05", help="OSM retrieval/snapshot date, e.g. 2025-05.")
    parser.add_argument("--source_format", default=".osm.pbf converted to .osm XML",
                        help="Original source format and conversion note.")

    parser.add_argument("--node_betweenness_sample", type=int, default=DEFAULT_SAMPLE_SIZE,
                        help="Sample size k for approximate node betweenness. Use >= node count for exact.")
    parser.add_argument("--edge_betweenness_sample", type=int, default=DEFAULT_SAMPLE_SIZE,
                        help="Sample size k for approximate edge betweenness. Use >= node count for exact.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampled betweenness.")

    parser.add_argument("--calculate_pagerank", type=str_to_bool, default=True)
    parser.add_argument("--calculate_eigenvector", type=str_to_bool, default=False,
                        help="Eigenvector centrality can be slow or fail to converge on large graphs.")

    parser.add_argument("--top_n", type=int, default=DEFAULT_TOP_N,
                        help="Number of top records written to top_nodes/top_edges CSV files.")

    parser.add_argument("--exclude_ways", default=None,
                        help="Optional CSV of OSM way ids to leave out of the graph "
                             "(columns osm_id, reason, source; note optional).")

    return parser.parse_args()


# =============================================================================
# GEOMETRY HELPERS
# =============================================================================

def segment_length_m(coords, avg_lat):
    """Approximate length in meters for lon/lat coordinates."""
    lat_to_m = 111320.0
    lon_to_m = 111320.0 * math.cos(math.radians(avg_lat))

    total = 0.0
    for i in range(len(coords) - 1):
        x1, y1 = coords[i]
        x2, y2 = coords[i + 1]
        dx = (x2 - x1) * lon_to_m
        dy = (y2 - y1) * lat_to_m
        total += math.sqrt(dx * dx + dy * dy)

    return total


def encode_gpkg_point(x, y):
    """GPKG geometry blob: 8-byte header, then WKB Point."""
    header = b"GP" + bytes([0]) + bytes([0x01]) + b"\x00\x00\x00\x00"
    wkb = struct.pack("<B", 1) + struct.pack("<I", 1) + struct.pack("<dd", x, y)
    return header + wkb


def encode_gpkg_linestring(coords):
    """GPKG geometry blob: 8-byte header, then WKB LineString."""
    header = b"GP" + bytes([0]) + bytes([0x01]) + b"\x00\x00\x00\x00"
    wkb = struct.pack("<B", 1) + struct.pack("<I", 2) + struct.pack("<I", len(coords))
    for x, y in coords:
        wkb += struct.pack("<dd", x, y)
    return header + wkb


# =============================================================================
# EXCLUDED WAYS
# =============================================================================

def load_exclusions(path):
    """{way_id: {reason, source, note}} from the exclusion CSV; {} when no path is given."""
    if not path:
        return {}
    if not os.path.exists(path):
        raise FileNotFoundError(f"--exclude_ways file not found: {path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    cols = {c.strip() for c in (rows[0].keys() if rows else []) if c}
    missing_cols = {"osm_id", "reason", "source"} - cols
    if rows and missing_cols:
        raise ValueError(f"{path}: missing columns {sorted(missing_cols)} (need osm_id, reason, source)")
    out = {}
    for i, r in enumerate(rows, start=2):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if not any(r.values()):
            continue
        ids = re.findall(r"\d+", r.get("osm_id", ""))
        if len(ids) != 1 or not r.get("reason") or not r.get("source"):
            raise ValueError(f"{path} row {i}: needs one osm_id (way), a reason and a source")
        out[ids[0]] = {"reason": r["reason"], "source": r["source"], "note": r.get("note", "")}
    return out


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# =============================================================================
# OSM XML SCANNING
# =============================================================================

def scan_highway_ways(osm_xml_path, excluded=None):
    print()
    print("=" * 78)
    print("PASS 1/3: SCANNING WAYS AND FILTERING TO highway=*")
    print("=" * 78)

    t0 = time.time()

    ways = []
    needed_node_ids = set()
    total_ways_seen = 0
    fclass_counts = Counter()
    excluded = excluded or {}
    excluded_found = {}                     # way id -> highway class it had

    context = ET.iterparse(osm_xml_path, events=("end",))

    for event, elem in context:
        if elem.tag != "way":
            continue

        total_ways_seen += 1
        tags = {t.get("k"): t.get("v") for t in elem.findall("tag")}

        if "highway" in tags and elem.get("id") in excluded:
            excluded_found[elem.get("id")] = tags.get("highway")
        elif "highway" in tags:
            nd_refs = [nd.get("ref") for nd in elem.findall("nd")]

            if len(nd_refs) >= 2:
                way_record = {
                    "osm_id": elem.get("id"),
                    "name": tags.get("name"),
                    "ref": tags.get("ref"),
                    "fclass": tags.get("highway"),
                    "bridge": tags.get("bridge") in ("yes", "true", "1"),
                    "tunnel": tags.get("tunnel") in ("yes", "true", "1"),
                    "layer": int(tags.get("layer", 0) or 0),
                    "oneway": tags.get("oneway") in ("yes", "true", "1"),
                    "nd_refs": nd_refs,
                }
                ways.append(way_record)
                needed_node_ids.update(nd_refs)
                fclass_counts[tags.get("highway")] += 1

        elem.clear()

    elapsed = time.time() - t0

    print(f"  Total ways seen          : {total_ways_seen:,}")
    print(f"  Highway ways kept        : {len(ways):,}")
    print(f"  Distinct node IDs needed : {len(needed_node_ids):,}")
    if excluded:
        print(f"  Ways excluded (list)     : {len(excluded_found):,} of {len(excluded):,} listed")
        for wid, fc in excluded_found.items():
            print(f"    w{wid} (highway={fc}): {excluded[wid]['reason']}")
        not_found = sorted(set(excluded) - set(excluded_found))
        if not_found:
            print(f"  WARNING: {len(not_found)} listed way(s) not in this XML: {', '.join(not_found)} "
                  "(already fixed in OSM, filtered out earlier, or a wrong id): drop the rows no longer needed")
    print(f"  Time                     : {elapsed:.2f}s")
    print()
    print("  Top highway classes:")
    for fclass, count in fclass_counts.most_common(15):
        print(f"    {str(fclass):22} {count:,}")

    return ways, needed_node_ids, fclass_counts, total_ways_seen, excluded_found


def scan_needed_node_coords(osm_xml_path, needed_node_ids):
    print()
    print("=" * 78)
    print("PASS 2/3: SCANNING NODES AND KEEPING ROAD-REFERENCED COORDINATES")
    print("=" * 78)

    t0 = time.time()

    coords = {}
    total_nodes_seen = 0

    context = ET.iterparse(osm_xml_path, events=("end",))

    for event, elem in context:
        if elem.tag != "node":
            continue

        total_nodes_seen += 1
        node_id = elem.get("id")

        if node_id in needed_node_ids:
            coords[node_id] = (float(elem.get("lon")), float(elem.get("lat")))

        elem.clear()

    elapsed = time.time() - t0
    missing = needed_node_ids - set(coords.keys())

    print(f"  Total nodes seen      : {total_nodes_seen:,}")
    print(f"  Coordinates kept      : {len(coords):,} of {len(needed_node_ids):,} needed")
    print(f"  Missing referenced IDs: {len(missing):,}")
    if missing:
        print("  WARNING: Missing node IDs usually occur when ways cross the clipped extract boundary.")
    print(f"  Time                  : {elapsed:.2f}s")

    return coords, total_nodes_seen, len(missing)


# =============================================================================
# GRAPH CONSTRUCTION
# =============================================================================

def build_graph_from_topology(ways, node_coords):
    """
    Build a MultiGraph from true OSM topology.

    Shape-only interior nodes are collapsed into longer edges unless they are:
    - way endpoints, or
    - nodes referenced by two or more distinct ways.
    """

    print()
    print("=" * 78)
    print("PASS 3/3: BUILDING GRAPH FROM REAL OSM TOPOLOGY")
    print("=" * 78)

    t0 = time.time()

    node_way_count = {}
    for way in ways:
        for node_id in set(way["nd_refs"]):
            node_way_count[node_id] = node_way_count.get(node_id, 0) + 1

    n_real_junctions = sum(1 for c in node_way_count.values() if c >= 2)
    n_one_way_nodes = sum(1 for c in node_way_count.values() if c == 1)

    print(f"  Nodes referenced by 2+ ways : {n_real_junctions:,}")
    print(f"  Nodes referenced by 1 way   : {n_one_way_nodes:,}")

    all_lats = [c[1] for c in node_coords.values()]
    avg_lat = sum(all_lats) / len(all_lats) if all_lats else 14.1

    G = nx.MultiGraph()
    edge_meta = {}
    n_skipped_missing_node = 0
    n_split_ways = 0

    for way in ways:
        nd_refs = way["nd_refs"]
        n = len(nd_refs)

        junction_positions = [
            i for i in range(n)
            if i == 0 or i == n - 1 or node_way_count.get(nd_refs[i], 0) >= 2
        ]

        if len(junction_positions) > 2:
            n_split_ways += 1

        for k in range(len(junction_positions) - 1):
            pi_start = junction_positions[k]
            pi_end = junction_positions[k + 1]
            sub_refs = nd_refs[pi_start:pi_end + 1]

            if any(r not in node_coords for r in sub_refs):
                n_skipped_missing_node += 1
                continue

            u_id, v_id = sub_refs[0], sub_refs[-1]
            if u_id == v_id:
                continue

            sub_coords = [node_coords[r] for r in sub_refs]
            length_m = segment_length_m(sub_coords, avg_lat)
            weight = length_m if length_m > 0 else 0.01

            key = G.add_edge(u_id, v_id, weight=weight)

            edge_meta[(u_id, v_id, key)] = {
                "osm_id": way["osm_id"],
                "name": way["name"],
                "ref": way["ref"],
                "fclass": way["fclass"],
                "bridge": way["bridge"],
                "tunnel": way["tunnel"],
                "layer": way["layer"],
                "oneway": way["oneway"],
                "length_m": length_m,
                "coords": sub_coords,
            }

    elapsed = time.time() - t0

    n_components = nx.number_connected_components(G) if G.number_of_nodes() else 0
    component_sizes = sorted((len(c) for c in nx.connected_components(G)), reverse=True) if G.number_of_nodes() else []
    largest_component_nodes = component_sizes[0] if component_sizes else 0
    largest_component_pct = largest_component_nodes / G.number_of_nodes() if G.number_of_nodes() else 0

    print(f"  Ways split at internal junctions : {n_split_ways:,}")
    print(f"  Graph nodes                      : {G.number_of_nodes():,}")
    print(f"  Graph edges                      : {G.number_of_edges():,}")
    print(f"  Skipped subsegments              : {n_skipped_missing_node:,}")
    print(f"  Connected components             : {n_components:,}")
    print(f"  Largest component                : {largest_component_nodes:,} nodes ({largest_component_pct:.1%})")
    if component_sizes:
        print(f"  Top component sizes              : {component_sizes[:5]}")
    print(f"  Time                             : {elapsed:.2f}s")

    graph_stats = {
        "graph_nodes": G.number_of_nodes(),
        "graph_edges": G.number_of_edges(),
        "connected_components": n_components,
        "largest_component_nodes": largest_component_nodes,
        "largest_component_pct": largest_component_pct,
        "ways_split_at_internal_junctions": n_split_ways,
        "skipped_subsegments_missing_nodes": n_skipped_missing_node,
    }

    return G, edge_meta, node_way_count, graph_stats


# =============================================================================
# CENTRALITY
# =============================================================================

def get_largest_component(G):
    largest_cc_nodes = max(nx.connected_components(G), key=len)
    return G.subgraph(largest_cc_nodes).copy()


def compute_node_metrics(G, node_way_count, sample_size, calculate_pagerank, calculate_eigenvector, seed):
    print()
    print("=" * 78)
    print("COMPUTING NODE CENTRALITY ON LARGEST CONNECTED COMPONENT")
    print("=" * 78)

    t0 = time.time()
    Gc = get_largest_component(G)

    print(f"  LCC nodes : {Gc.number_of_nodes():,}")
    print(f"  LCC edges : {Gc.number_of_edges():,}")

    metrics = {}

    print("  Degree centrality...")
    degree_centrality = nx.degree_centrality(Gc)

    print("  Graph degree...")
    graph_degree = dict(Gc.degree())

    print("  Closeness centrality...")
    closeness = nx.closeness_centrality(Gc, distance="weight")

    k = min(sample_size, Gc.number_of_nodes())
    exact = k >= Gc.number_of_nodes()

    print(f"  Node betweenness centrality ({'exact' if exact else f'approximate, k={k}'})...")
    node_betweenness = nx.betweenness_centrality(
        Gc,
        k=None if exact else k,
        weight="weight",
        seed=seed,
        normalized=True,
    )

    if calculate_pagerank:
        print("  PageRank...")
        pagerank = nx.pagerank(Gc, weight="weight")
    else:
        pagerank = {}

    if calculate_eigenvector:
        print("  Eigenvector centrality...")
        try:
            eigenvector = nx.eigenvector_centrality(
                Gc,
                weight="weight",
                max_iter=1000,
                tol=1e-06,
            )
        except Exception as exc:
            print(f"  WARNING: Eigenvector centrality failed: {exc}")
            eigenvector = {}
    else:
        eigenvector = {}

    for node_id in Gc.nodes():
        metrics[node_id] = {
            "osm_degree": node_way_count.get(node_id, 1),
            "graph_degree": graph_degree.get(node_id, 0),
            "degree_centrality": degree_centrality.get(node_id, 0.0),
            "closeness_centrality": closeness.get(node_id, 0.0),
            "node_betweenness_centrality": node_betweenness.get(node_id, 0.0),
            "pagerank": pagerank.get(node_id, 0.0),
            "eigenvector_centrality": eigenvector.get(node_id, 0.0),
        }

    elapsed = time.time() - t0
    print(f"  Node metrics done in {elapsed:.1f}s")

    return metrics, Gc


def compute_edge_betweenness(Gc, sample_size, seed):
    print()
    print("=" * 78)
    print("COMPUTING EDGE BETWEENNESS CENTRALITY ON LARGEST CONNECTED COMPONENT")
    print("=" * 78)

    k = min(sample_size, Gc.number_of_nodes())
    exact = k >= Gc.number_of_nodes()

    print(f"  Edge betweenness ({'exact' if exact else f'approximate, k={k}'})...")
    t0 = time.time()

    edge_betweenness = nx.edge_betweenness_centrality(
        Gc,
        k=None if exact else k,
        weight="weight",
        seed=seed,
        normalized=True,
    )

    elapsed = time.time() - t0
    print(f"  Edge betweenness done in {elapsed:.1f}s")

    return edge_betweenness


# =============================================================================
# GPKG SETUP
# =============================================================================

def initialize_gpkg(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS gpkg_spatial_ref_sys (
            srs_name TEXT NOT NULL,
            srs_id INTEGER NOT NULL PRIMARY KEY,
            organization TEXT NOT NULL,
            organization_coordsys_id INTEGER NOT NULL,
            definition TEXT NOT NULL,
            description TEXT
        );

        INSERT OR IGNORE INTO gpkg_spatial_ref_sys VALUES
            ('WGS 84 geodetic', 4326, 'EPSG', 4326,
             'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
             'longitude/latitude coordinates in decimal degrees');

        CREATE TABLE IF NOT EXISTS gpkg_contents (
            table_name TEXT NOT NULL PRIMARY KEY,
            data_type TEXT NOT NULL,
            identifier TEXT,
            description TEXT DEFAULT '',
            last_change TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S.000Z','now')),
            min_x REAL,
            min_y REAL,
            max_x REAL,
            max_y REAL,
            srs_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS gpkg_geometry_columns (
            table_name TEXT NOT NULL,
            column_name TEXT NOT NULL,
            geometry_type_name TEXT NOT NULL,
            srs_id INTEGER NOT NULL,
            z TINYINT NOT NULL,
            m TINYINT NOT NULL,
            CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name)
        );
    """)


# =============================================================================
# OUTPUT WRITERS
# =============================================================================

def rank_descending(values_dict):
    ordered = sorted(values_dict.items(), key=lambda kv: kv[1], reverse=True)
    return {k: i + 1 for i, (k, v) in enumerate(ordered)}


def write_node_outputs(node_metrics, node_coords, output_dir, label, top_n):
    print()
    print("=" * 78)
    print("WRITING NODE OUTPUTS")
    print("=" * 78)

    processed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = []
    for node_id, m in node_metrics.items():
        if node_id not in node_coords:
            continue
        lon, lat = node_coords[node_id]
        rows.append({
            "node_id": node_id,
            "lon": lon,
            "lat": lat,
            **m,
            "pipeline_version": PIPELINE_VERSION,
            "processed_at": processed_at,
        })

    csv_path = os.path.join(output_dir, f"osm_nodes_{label}.csv")
    fieldnames = [
        "node_id", "lon", "lat",
        "osm_degree", "graph_degree",
        "degree_centrality", "closeness_centrality",
        "node_betweenness_centrality", "pagerank", "eigenvector_centrality",
        "pipeline_version", "processed_at",
    ]

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

    print(f"  Node CSV written  : {csv_path}")

    gpkg_path = os.path.join(output_dir, f"osm_nodes_{label}.gpkg")
    if os.path.exists(gpkg_path):
        os.remove(gpkg_path)

    conn = sqlite3.connect(gpkg_path)
    initialize_gpkg(conn)

    conn.executescript("""
        CREATE TABLE nodes (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id TEXT,
            geom BLOB,
            lon REAL,
            lat REAL,
            osm_degree INTEGER,
            graph_degree INTEGER,
            degree_centrality REAL,
            closeness_centrality REAL,
            node_betweenness_centrality REAL,
            pagerank REAL,
            eigenvector_centrality REAL,
            pipeline_version TEXT,
            processed_at TEXT
        );
    """)

    conn.execute("""
        INSERT OR IGNORE INTO gpkg_contents (table_name, data_type, identifier, srs_id)
        VALUES ('nodes', 'features', 'nodes', 4326)
    """)
    conn.execute("""
        INSERT OR IGNORE INTO gpkg_geometry_columns
        (table_name, column_name, geometry_type_name, srs_id, z, m)
        VALUES ('nodes', 'geom', 'POINT', 4326, 0, 0)
    """)

    for r in rows:
        conn.execute("""
            INSERT INTO nodes
            (node_id, geom, lon, lat, osm_degree, graph_degree,
             degree_centrality, closeness_centrality, node_betweenness_centrality,
             pagerank, eigenvector_centrality, pipeline_version, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            r["node_id"],
            encode_gpkg_point(r["lon"], r["lat"]),
            r["lon"], r["lat"],
            r["osm_degree"], r["graph_degree"],
            r["degree_centrality"], r["closeness_centrality"],
            r["node_betweenness_centrality"],
            r["pagerank"], r["eigenvector_centrality"],
            r["pipeline_version"], r["processed_at"],
        ))

    conn.commit()
    conn.close()

    print(f"  Node GPKG written : {gpkg_path}")

    top_path = os.path.join(output_dir, f"top{top_n}_nodes_{label}.csv")
    top_rows = sorted(rows, key=lambda r: r["node_betweenness_centrality"], reverse=True)[:top_n]

    with open(top_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in top_rows:
            writer.writerow(r)

    print(f"  Top nodes written : {top_path}")

    return csv_path, gpkg_path, top_path, rows


def write_edge_outputs(edge_meta, edge_betweenness, Gc, output_dir, label, top_n):
    print()
    print("=" * 78)
    print("WRITING EDGE OUTPUTS")
    print("=" * 78)

    processed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = []
    for (u, v, key), meta in edge_meta.items():
        if u not in Gc or v not in Gc or not Gc.has_edge(u, v, key):
            continue

        value = edge_betweenness.get((u, v, key), edge_betweenness.get((v, u, key), 0.0))

        rows.append({
            "u": u,
            "v": v,
            "key": key,
            "osm_id": meta["osm_id"],
            "name": meta["name"],
            "ref": meta["ref"],
            "fclass": meta["fclass"],
            "bridge": int(bool(meta["bridge"])),
            "tunnel": int(bool(meta["tunnel"])),
            "layer": meta["layer"],
            "oneway": int(bool(meta["oneway"])),
            "length_m": round(meta["length_m"], 3),
            "edge_betweenness_centrality": value,
            "coords": meta["coords"],
            "pipeline_version": PIPELINE_VERSION,
            "processed_at": processed_at,
        })

    edge_rank = rank_descending({i: r["edge_betweenness_centrality"] for i, r in enumerate(rows)})
    for i, r in enumerate(rows):
        r["edge_betweenness_rank"] = edge_rank[i]

    csv_path = os.path.join(output_dir, f"osm_edges_{label}.csv")
    fieldnames = [
        "u", "v", "key", "osm_id", "name", "ref", "fclass",
        "bridge", "tunnel", "layer", "oneway",
        "length_m", "edge_betweenness_centrality", "edge_betweenness_rank",
        "pipeline_version", "processed_at",
    ]

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r[k] for k in fieldnames})

    print(f"  Edge CSV written  : {csv_path}")

    gpkg_path = os.path.join(output_dir, f"osm_edges_{label}.gpkg")
    if os.path.exists(gpkg_path):
        os.remove(gpkg_path)

    conn = sqlite3.connect(gpkg_path)
    initialize_gpkg(conn)

    conn.executescript("""
        CREATE TABLE edges (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            u TEXT,
            v TEXT,
            edge_key INTEGER,
            osm_id TEXT,
            name TEXT,
            ref TEXT,
            fclass TEXT,
            bridge INTEGER,
            tunnel INTEGER,
            layer INTEGER,
            oneway INTEGER,
            geom BLOB,
            length_m REAL,
            edge_betweenness_centrality REAL,
            edge_betweenness_rank INTEGER,
            pipeline_version TEXT,
            processed_at TEXT
        );
    """)

    conn.execute("""
        INSERT OR IGNORE INTO gpkg_contents (table_name, data_type, identifier, srs_id)
        VALUES ('edges', 'features', 'edges', 4326)
    """)
    conn.execute("""
        INSERT OR IGNORE INTO gpkg_geometry_columns
        (table_name, column_name, geometry_type_name, srs_id, z, m)
        VALUES ('edges', 'geom', 'LINESTRING', 4326, 0, 0)
    """)

    for r in rows:
        conn.execute("""
            INSERT INTO edges
            (u, v, edge_key, osm_id, name, ref, fclass, bridge, tunnel,
             layer, oneway, geom, length_m, edge_betweenness_centrality,
             edge_betweenness_rank, pipeline_version, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            r["u"], r["v"], r["key"], r["osm_id"], r["name"], r["ref"], r["fclass"],
            r["bridge"], r["tunnel"], r["layer"], r["oneway"],
            encode_gpkg_linestring(r["coords"]),
            r["length_m"], r["edge_betweenness_centrality"],
            r["edge_betweenness_rank"], r["pipeline_version"], r["processed_at"],
        ))

    conn.commit()
    conn.close()

    print(f"  Edge GPKG written : {gpkg_path}")

    top_path = os.path.join(output_dir, f"top{top_n}_edges_{label}.csv")
    top_rows = sorted(rows, key=lambda r: r["edge_betweenness_centrality"], reverse=True)[:top_n]

    with open(top_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in top_rows:
            writer.writerow({k: r[k] for k in fieldnames})

    print(f"  Top edges written : {top_path}")

    return csv_path, gpkg_path, top_path, rows


def write_summary_and_metadata(
    output_dir,
    label,
    args,
    scan_stats,
    graph_stats,
    node_rows,
    edge_rows,
    start_time,
):
    print()
    print("=" * 78)
    print("WRITING SUMMARY AND METADATA")
    print("=" * 78)

    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    runtime_seconds = round(time.time() - start_time, 2)

    total_edge_length_m = sum(r["length_m"] for r in edge_rows)
    fclass_counts = Counter(r["fclass"] for r in edge_rows)
    fclass_length = Counter()
    for r in edge_rows:
        fclass_length[r["fclass"]] += r["length_m"]

    summary_path = os.path.join(output_dir, f"network_summary_{label}.csv")

    with open(summary_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["section", "metric", "value"])

        writer.writerow(["dataset", "pipeline_version", PIPELINE_VERSION])
        writer.writerow(["dataset", "script_version", SCRIPT_VERSION])
        writer.writerow(["dataset", "city", args.city])
        writer.writerow(["dataset", "country", args.country])
        writer.writerow(["dataset", "osm_snapshot_date", args.osm_snapshot_date])
        writer.writerow(["dataset", "source_format", args.source_format])
        writer.writerow(["dataset", "created_at", created_at])
        writer.writerow(["dataset", "runtime_seconds", runtime_seconds])

        for k, v in scan_stats.items():
            writer.writerow(["scan", k, v])

        rec = getattr(args, "exclusions_record", None)
        if rec:
            writer.writerow(["parameters", "exclude_ways_file", rec["file"]])
            writer.writerow(["parameters", "exclude_ways_sha256", rec["sha256"]])
            for w in rec["ways"]:
                writer.writerow(["excluded_way", w["osm_id"],
                                 f"{w['reason']} [{w['source']}]" + ("" if w["found"] else " (not in input)")])

        for k, v in graph_stats.items():
            writer.writerow(["graph", k, v])

        writer.writerow(["network", "nodes_in_output_lcc", len(node_rows)])
        writer.writerow(["network", "edges_in_output_lcc", len(edge_rows)])
        writer.writerow(["network", "total_edge_length_m_lcc", round(total_edge_length_m, 3)])
        writer.writerow(["network", "total_edge_length_km_lcc", round(total_edge_length_m / 1000.0, 3)])

        writer.writerow(["parameters", "node_betweenness_sample", args.node_betweenness_sample])
        writer.writerow(["parameters", "edge_betweenness_sample", args.edge_betweenness_sample])
        writer.writerow(["parameters", "seed", args.seed])
        writer.writerow(["parameters", "calculate_pagerank", args.calculate_pagerank])
        writer.writerow(["parameters", "calculate_eigenvector", args.calculate_eigenvector])

        for fclass, count in fclass_counts.most_common():
            writer.writerow(["road_class_count", fclass, count])

        for fclass, length_m in fclass_length.most_common():
            writer.writerow(["road_class_length_m", fclass, round(length_m, 3)])

    print(f"  Summary CSV written : {summary_path}")

    metadata = {
        "dataset_name": f"{args.city} Urban Road Network Baseline",
        "city": args.city,
        "country": args.country,
        "label": label,
        "osm_snapshot_date": args.osm_snapshot_date,
        "source": "OpenStreetMap",
        "source_format": args.source_format,
        "processing_input": str(args.osm_xml),
        "pipeline_version": PIPELINE_VERSION,
        "script_version": SCRIPT_VERSION,
        "created_at": created_at,
        "runtime_seconds": runtime_seconds,
        "crs": "EPSG:4326",
        "graph_construction": {
            "topology": "OSM node IDs and way references",
            "interior_shape_nodes": "collapsed unless endpoint or referenced by two or more OSM ways",
            "edge_weight": "approximate segment length in meters"
        },
        "metrics": {
            "nodes": [
                "osm_degree",
                "graph_degree",
                "degree_centrality",
                "closeness_centrality",
                "node_betweenness_centrality",
                "pagerank",
                "eigenvector_centrality"
            ],
            "edges": [
                "length_m",
                "edge_betweenness_centrality",
                "edge_betweenness_rank"
            ],
            "betweenness_note": (
                "Betweenness centrality is exact only when the sample size is greater than "
                "or equal to the number of nodes in the largest connected component; otherwise "
                "NetworkX sampled approximation is used."
            )
        },
        "parameters": {
            "node_betweenness_sample": args.node_betweenness_sample,
            "edge_betweenness_sample": args.edge_betweenness_sample,
            "seed": args.seed,
            "calculate_pagerank": args.calculate_pagerank,
            "calculate_eigenvector": args.calculate_eigenvector,
            "top_n": args.top_n
        },
        "excluded_ways": getattr(args, "exclusions_record", None),
        "scan_stats": scan_stats,
        "graph_stats": graph_stats,
        "output_counts": {
            "nodes_lcc": len(node_rows),
            "edges_lcc": len(edge_rows),
            "total_edge_length_m_lcc": round(total_edge_length_m, 3)
        },
        "road_class_counts_lcc": dict(fclass_counts),
        "road_class_length_m_lcc": {k: round(v, 3) for k, v in fclass_length.items()},
    }

    metadata_path = os.path.join(output_dir, f"network_metadata_{label}.json")
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)

    print(f"  Metadata JSON written : {metadata_path}")

    return summary_path, metadata_path


# =============================================================================
# MAIN
# =============================================================================

def main():
    args = parse_arguments()
    start_time = time.time()

    os.makedirs(args.output_dir, exist_ok=True)
    log_path = os.path.join(args.output_dir, f"processing_log_{args.label}.txt")

    tee = TeeLogger(log_path)
    original_stdout = sys.stdout
    sys.stdout = tee

    try:
        print()
        print("=" * 78)
        print(f"  {PIPELINE_VERSION}  v{SCRIPT_VERSION}")
        print("=" * 78)
        print(f"  OSM XML                  : {args.osm_xml}")
        print(f"  Output dir               : {args.output_dir}")
        print(f"  Label                    : {args.label}")
        print(f"  City                     : {args.city}")
        print(f"  Country                  : {args.country}")
        print(f"  OSM snapshot date        : {args.osm_snapshot_date}")
        print(f"  Node betweenness sample  : {args.node_betweenness_sample}")
        print(f"  Edge betweenness sample  : {args.edge_betweenness_sample}")
        print(f"  PageRank                 : {args.calculate_pagerank}")
        print(f"  Eigenvector              : {args.calculate_eigenvector}")
        print(f"  Seed                     : {args.seed}")
        print(f"  Exclude ways             : {args.exclude_ways or 'none'}")

        if not os.path.exists(args.osm_xml):
            raise FileNotFoundError(f"OSM XML not found: {args.osm_xml}")

        excluded = load_exclusions(args.exclude_ways)
        ways, needed_node_ids, fclass_counts_raw, total_ways_seen, excluded_found = scan_highway_ways(
            args.osm_xml, excluded)
        args.exclusions_record = None
        if args.exclude_ways:
            args.exclusions_record = {
                "file": str(args.exclude_ways),
                "sha256": file_sha256(args.exclude_ways),
                "ways": [{"osm_id": wid, "highway": excluded_found.get(wid), "found": wid in excluded_found,
                          **meta} for wid, meta in excluded.items()],
            }
        node_coords, total_nodes_seen, missing_node_count = scan_needed_node_coords(args.osm_xml, needed_node_ids)

        scan_stats = {
            "total_ways_seen": total_ways_seen,
            "highway_ways_kept": len(ways),
            "needed_node_ids": len(needed_node_ids),
            "total_nodes_seen": total_nodes_seen,
            "coordinates_kept": len(node_coords),
            "missing_referenced_node_ids": missing_node_count,
            "excluded_ways_removed": len(excluded_found),
            "raw_highway_class_counts": dict(fclass_counts_raw),
        }

        G, edge_meta, node_way_count, graph_stats = build_graph_from_topology(ways, node_coords)

        if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
            raise RuntimeError("Graph is empty after OSM parsing. Check input extract and highway tags.")

        node_metrics, Gc = compute_node_metrics(
            G=G,
            node_way_count=node_way_count,
            sample_size=args.node_betweenness_sample,
            calculate_pagerank=args.calculate_pagerank,
            calculate_eigenvector=args.calculate_eigenvector,
            seed=args.seed,
        )

        edge_betweenness = compute_edge_betweenness(
            Gc=Gc,
            sample_size=args.edge_betweenness_sample,
            seed=args.seed,
        )

        node_csv, node_gpkg, top_nodes, node_rows = write_node_outputs(
            node_metrics=node_metrics,
            node_coords=node_coords,
            output_dir=args.output_dir,
            label=args.label,
            top_n=args.top_n,
        )

        edge_csv, edge_gpkg, top_edges, edge_rows = write_edge_outputs(
            edge_meta=edge_meta,
            edge_betweenness=edge_betweenness,
            Gc=Gc,
            output_dir=args.output_dir,
            label=args.label,
            top_n=args.top_n,
        )

        summary_csv, metadata_json = write_summary_and_metadata(
            output_dir=args.output_dir,
            label=args.label,
            args=args,
            scan_stats=scan_stats,
            graph_stats=graph_stats,
            node_rows=node_rows,
            edge_rows=edge_rows,
            start_time=start_time,
        )

        print()
        print("=" * 78)
        print("DONE")
        print("=" * 78)
        print(f"  Nodes CSV       : {node_csv}")
        print(f"  Nodes GPKG      : {node_gpkg}")
        print(f"  Edges CSV       : {edge_csv}")
        print(f"  Edges GPKG      : {edge_gpkg}")
        print(f"  Top nodes       : {top_nodes}")
        print(f"  Top edges       : {top_edges}")
        print(f"  Summary CSV     : {summary_csv}")
        print(f"  Metadata JSON   : {metadata_json}")
        print(f"  Processing log  : {log_path}")
        print()

    finally:
        sys.stdout.flush()
        sys.stdout = original_stdout
        tee.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)

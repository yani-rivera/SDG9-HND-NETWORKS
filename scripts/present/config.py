"""Load and check the presentation config. All paths are relative to the project root."""
import os
import yaml

REQUIRED = {
    "area": ["id", "title", "report_boundary", "analysis_boundary"],
    "inputs": ["network_dir", "label", "metric", "rank", "class_field", "osm_snapshot_date", "osm_source"],
}


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    missing = [f"{sec}.{k}" for sec, keys in REQUIRED.items() for k in keys if k not in (cfg.get(sec) or {})]
    if missing:
        raise SystemExit("config: missing keys: " + ", ".join(missing))
    for key in ("report_boundary", "analysis_boundary"):
        p = cfg["area"][key]
        if not os.path.exists(p):
            raise SystemExit(f"config: area.{key} not found: {p} (run from the project root)")
    nd = cfg["inputs"]["network_dir"]
    if not os.path.isdir(nd):
        raise SystemExit(f"config: inputs.network_dir not found: {nd} (run from the project root)")
    c = cfg.get("classes") or {}
    n = int(c.get("n", 6))
    for key in ("colors", "widths"):
        if isinstance(c.get(key), list) and len(c[key]) != n:
            raise SystemExit(f"config: classes.{key} has {len(c[key])} entries but classes.n is {n}")
    cfg.setdefault("output", {}).setdefault("dir", f"output/present_{cfg['area']['id']}")
    return cfg


def edges_path(cfg, ext="gpkg"):
    i = cfg["inputs"]
    return os.path.join(i["network_dir"], f"osm_edges_{i['label']}.{ext}")


def nodes_path(cfg, ext="gpkg"):
    i = cfg["inputs"]
    return os.path.join(i["network_dir"], f"osm_nodes_{i['label']}.{ext}")


def section(cfg, name):
    """A section that may be absent; returns {} and treats make: false as off."""
    s = cfg.get(name) or {}
    return s if s.get("make", True) else {}

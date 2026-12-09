"""Provenance record for a presentation run (same convention as the other pipelines)."""
import hashlib
import json
import os
import platform
import sys
import time
from importlib import metadata

SCRIPT_VERSION = "1.15.8"
PACKAGES = ["geopandas", "pyogrio", "shapely", "pyproj", "matplotlib", "PyYAML", "numpy", "pandas"]


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _pkg_versions():
    out = {}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = None
    return out


class Provenance:
    def __init__(self, cfg, config_path):
        self.started = time.time()
        self.rec = {
            "stage": "present",
            "script_version": SCRIPT_VERSION,
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": platform.python_version(),
            "platform": f"{platform.system()} {platform.machine()}",
            "packages": _pkg_versions(),
            "config_path": config_path,
            "config_sha256": sha256(config_path),
            "osm_source": cfg["inputs"]["osm_source"],
            "osm_snapshot_date": str(cfg["inputs"]["osm_snapshot_date"]),
            "boundaries_source": cfg["area"].get("boundaries_source"),
            "inputs": {},
            "outputs": [],
            "stats": {},
            "warnings": [],
        }

    def input(self, label, path):
        if path and os.path.exists(path):
            self.rec["inputs"][label] = {"path": path, "sha256": sha256(path)}

    def output(self, path):
        self.rec["outputs"].append(path)

    def stat(self, key, value):
        self.rec["stats"][key] = value

    def warn(self, msg):
        print("  WARNING:", msg, file=sys.stderr)
        self.rec["warnings"].append(msg)

    def write(self, path):
        self.rec["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.rec["runtime_s"] = round(time.time() - self.started, 1)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.rec, fh, indent=2, ensure_ascii=False, default=str)
        return path

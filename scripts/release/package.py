"""Release packages for one city, ready to upload (Zenodo record or GitHub release).

Reads the city's present config (area.id, output.dir, viewer.site_dir) and writes, into
release/<ID>_v<version>/:

  <ID>_v<version>_data.zip      network GeoPackage + every CSV the run wrote (utf-8-sig as written)
  <ID>_v<version>_figures.zip   posters, bridge maps and graphs (png, pdf, svg)
  <ID>_v<version>_viewer.zip    a self-contained viewer with this city only (serve it with any web server)
  <ID>_v<version>_docs.zip      README, LICENSE, CITATION.cff, docs/*.md and the config used for the run
  provenance_<ID>.json          copied as it is (also inside nothing else: upload it loose)
  MANIFEST_<ID>_v<version>.csv  every file in every package: package, path, bytes, sha256 (utf-8-sig)
  release_<ID>_v<version>.json  what was packaged, from where, when, with which script version

Pure Python (zipfile, hashlib): runs the same on macOS, Linux and Windows.
Run from the project root:
  python scripts/release/package.py --config config/present_TGU.yaml --version 1.1
"""
import argparse
import csv
import datetime as dt
import fnmatch
import hashlib
import json
import os
import sys
import zipfile

import yaml

SCRIPT_VERSION = "1.0.0"

DEFAULTS = {
    "out_root": "release",
    "data": ["*.gpkg", "*.csv"],
    "figures": ["*.png", "*.pdf", "*.svg"],
    "docs": ["README.md", "LICENSE", "CITATION.cff", "docs/*.md"],
    "viewer_files": ["index.html", "app.js", "style.css", "logo.*", "vendor/*"],
    "max_package_mb": 500,              # warn above this (Zenodo allows more, uploads get slow)
}


# --- small helpers ------------------------------------------------------------------------------

def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def match_files(root, patterns, recursive=False):
    """Files under root matching any pattern (patterns may contain a folder, e.g. docs/*.md)."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        rel_dir = os.path.relpath(dirpath, root)
        if rel_dir != "." and not recursive and not any("/" in p for p in patterns):
            continue
        for f in filenames:
            rel = f if rel_dir == "." else os.path.join(rel_dir, f).replace(os.sep, "/")
            if any(fnmatch.fnmatch(rel, p) for p in patterns):
                found.append(rel)
    return sorted(found)


def write_zip(zip_path, items):
    """items: list of (source_path or None, name_in_zip, bytes_or_None). Returns manifest rows."""
    rows = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for src, arc, data in items:
            if data is not None:
                z.writestr(arc, data)
                size, digest = len(data), hashlib.sha256(data).hexdigest()
            else:
                z.write(src, arc)
                size, digest = os.path.getsize(src), sha256(src)
            rows.append({"package": os.path.basename(zip_path), "path": arc, "bytes": size, "sha256": digest})
    return rows


def load_yaml(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


# --- the packages -------------------------------------------------------------------------------

def output_items(out_dir, patterns, skip=()):
    files = [f for f in match_files(out_dir, patterns) if os.path.basename(f) not in skip]
    return [(os.path.join(out_dir, f), f, None) for f in files]


def viewer_items(site_dir, city, patterns):
    """This city's data plus the shared page files; cities.json rewritten to this city only."""
    ddir = os.path.join(site_dir, "data", city)
    if not os.path.isfile(os.path.join(ddir, "meta.json")):
        raise SystemExit(f"viewer: {ddir}/meta.json not found; run present.py for this city first")
    items = [(os.path.join(site_dir, f), f, None) for f in match_files(site_dir, patterns)]
    for f in match_files(ddir, ["*"], recursive=True):
        items.append((os.path.join(ddir, f), f"data/{city}/{f}", None))
    cj = load_json(os.path.join(site_dir, "data", "cities.json")) or {"cities": []}
    mine = [c for c in cj.get("cities", []) if str(c.get("id")) == city] or [{"id": city, "name": city}]
    items.append((None, "data/cities.json",
                  json.dumps({"cities": mine}, ensure_ascii=False, indent=1).encode("utf-8")))
    items.append((None, "HOW_TO_OPEN.txt", (
        "This viewer loads its data with fetch(), so open it through a web server, not by double-clicking.\n"
        "From this folder:  python -m http.server 8000   then visit http://localhost:8000\n"
        "Or upload the folder to any static host (e.g. GitHub Pages).\n").encode("utf-8")))
    return items


def load_json(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def docs_items(project_root, patterns, config_path):
    items = [(os.path.join(project_root, f), f, None) for f in match_files(project_root, patterns)]
    items.append((config_path, "config/" + os.path.basename(config_path), None))   # the config used
    return items


# --- main ---------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="the city's present config, e.g. config/present_TGU.yaml")
    ap.add_argument("--version", required=True, help="dataset version for the file names, e.g. 1.1")
    ap.add_argument("--release-config", default=None, help="optional YAML overriding the defaults above")
    ap.add_argument("--only", default=None, help="comma list of packages: data,figures,viewer,docs")
    a = ap.parse_args(argv)

    cfg = load_yaml(a.config)
    opt = dict(DEFAULTS)
    if a.release_config:
        opt.update(load_yaml(a.release_config))
    city = str(cfg["area"]["id"])
    out_dir = cfg["output"]["dir"]
    site_dir = (cfg.get("viewer") or {}).get("site_dir") or os.path.join(out_dir, "viewer")
    prov_name = (cfg.get("provenance") or {}).get("output", "provenance.json")
    prov_path = os.path.join(out_dir, prov_name)
    if not os.path.isdir(out_dir):
        raise SystemExit(f"{out_dir} not found; run present.py with this config first")
    if not os.path.exists(prov_path):
        raise SystemExit(f"{prov_path} not found; a release needs the run's provenance")

    tag = f"{city}_v{a.version}"
    rel_dir = os.path.join(opt["out_root"], tag)
    os.makedirs(rel_dir, exist_ok=True)
    want = {s.strip() for s in a.only.split(",")} if a.only else {"data", "figures", "viewer", "docs"}

    plan = {
        "data": lambda: output_items(out_dir, opt["data"]),
        "figures": lambda: output_items(out_dir, opt["figures"]),
        "viewer": lambda: viewer_items(site_dir, city, opt["viewer_files"]),
        "docs": lambda: docs_items(".", opt["docs"], a.config),
    }
    manifest, packages = [], {}
    for name in ("data", "figures", "viewer", "docs"):
        if name not in want:
            continue
        items = plan[name]()
        if not items:
            print(f"  WARNING: {name}: nothing to package", file=sys.stderr)
            continue
        zp = os.path.join(rel_dir, f"{tag}_{name}.zip")
        rows = write_zip(zp, items)
        manifest += rows
        mb = os.path.getsize(zp) / 1e6
        packages[name] = {"file": os.path.basename(zp), "files": len(rows), "mb": round(mb, 2), "sha256": sha256(zp)}
        flag = "  (large)" if mb > float(opt["max_package_mb"]) else ""
        print(f"  {name:8s} {len(rows):5d} files  {mb:8.1f} MB  {os.path.basename(zp)}{flag}")

    # provenance goes loose, next to the packages
    loose = os.path.join(rel_dir, prov_name)
    with open(prov_path, "rb") as src, open(loose, "wb") as dst:
        dst.write(src.read())
    manifest.append({"package": "(loose)", "path": prov_name, "bytes": os.path.getsize(loose), "sha256": sha256(loose)})

    mpath = os.path.join(rel_dir, f"MANIFEST_{tag}.csv")
    with open(mpath, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["package", "path", "bytes", "sha256"])
        w.writeheader()
        w.writerows(manifest)

    run = load_json(prov_path) or {}
    rec = {
        "release": tag, "city": city, "dataset_version": a.version,
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "package_script": {"name": "scripts/release/package.py", "version": SCRIPT_VERSION},
        "pipeline_script_version": run.get("script_version"),
        "osm_snapshot_date": str((cfg.get("inputs") or {}).get("osm_snapshot_date", "")),
        "config": a.config, "output_dir": out_dir, "site_dir": site_dir,
        "packages": packages, "manifest": os.path.basename(mpath),
    }
    with open(os.path.join(rel_dir, f"release_{tag}.json"), "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=1)
    print(f"done -> {rel_dir}  (upload the zips, {prov_name}, MANIFEST and release json)")


if __name__ == "__main__":
    main()

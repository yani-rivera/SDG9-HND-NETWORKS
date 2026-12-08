"""osmium steps: clip to the polygon, keep roads, convert to OSM XML. No shell is used."""
import shutil
import subprocess
import time


def osmium_version():
    exe = shutil.which("osmium")
    if not exe:
        raise SystemExit("osmium not found. Install osmium-tool (e.g. conda install -c conda-forge osmium-tool)")
    out = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.splitlines()
    return exe, (out[0] if out else "unknown")


def run(cmd, dry, prov, name):
    shown = " ".join(cmd)
    print(f"  $ {shown}")
    if dry:
        prov.step(name, shown, note="dry run")
        return
    t = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"{name} failed:\n{r.stderr.strip()}")
    prov.step(name, shown, round(time.time() - t, 1))


def clip_roads(exe, src_pbf, polygon, out_dir, city, filt, strategy, dry, prov):
    clip = f"{out_dir}/{city}.osm.pbf"
    roads = f"{out_dir}/{city}_roads.osm.pbf"
    xml = f"{out_dir}/{city}.osm"
    run([exe, "extract", "-p", polygon, "-s", strategy, src_pbf, "-o", clip, "--overwrite"],
        dry, prov, "osmium extract")
    run([exe, "tags-filter", clip, *filt, "-o", roads, "--overwrite"], dry, prov, "osmium tags-filter")
    run([exe, "cat", roads, "-o", xml, "--overwrite"], dry, prov, "osmium cat")
    return clip, roads, xml

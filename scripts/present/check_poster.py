"""Check a finished poster: colour-blind views, greyscale and phone size. Standalone.

Run from the project root:
    python scripts/present/check_poster.py output/present_SPS_METRO/poster_SPS_METRO_graphite.png
    python scripts/present/check_poster.py output/present_SPS_METRO/poster_*.png      (several)

Writes next to each poster, in a poster_checks/ folder:
    <name>_check.png   one sheet: normal, deuteranopia, protanopia, tritanopia, greyscale
    <name>_phone.png   the poster at 390 px wide (open at 100 %)
    <name>_check.json  provenance (tool version, model, inputs, outputs)

Colour-vision model: Machado, Oliveira & Fernandes (2009), severity 100, via `colorspacious`
(pip install colorspacious). Needs Pillow, numpy, matplotlib.
"""
import argparse
import glob
import json
import os
import platform
import sys
import time
from importlib import metadata

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prov import SCRIPT_VERSION, sha256  # noqa: E402

VIEWS = [("normal", None), ("deuteranopia", "deuteranomaly"),
         ("protanopia", "protanomaly"), ("tritanopia", "tritanomaly"), ("greyscale", "grey")]
MODEL = "Machado et al. 2009, severity 100 (colorspacious)"


def simulate(rgb, kind):
    """rgb: float array 0..1 (H, W, 3). Returns the simulated view, 0..1."""
    if kind is None:
        return rgb
    if kind == "grey":
        y = rgb @ np.array([0.2126, 0.7152, 0.0722])
        return np.repeat(y[..., None], 3, axis=2)
    try:
        from colorspacious import cspace_convert
    except ImportError:
        raise SystemExit("colour-blind views need 'colorspacious' (pip install colorspacious)")
    space = {"name": "sRGB1+CVD", "cvd_type": kind, "severity": 100}
    return np.clip(cspace_convert(rgb, space, "sRGB1"), 0, 1)


def check(path, max_side=1200, phone_px=390):
    out_dir = os.path.join(os.path.dirname(path) or ".", "poster_checks")
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    im = Image.open(path).convert("RGB")
    small = im.copy()
    small.thumbnail((max_side, max_side))
    rgb = np.asarray(small, dtype=float) / 255.0

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    h, w = rgb.shape[:2]
    fig, axes = plt.subplots(1, len(VIEWS), figsize=(4 * len(VIEWS), 4 * h / w + 0.6), dpi=150)
    for ax, (label, kind) in zip(axes, VIEWS):
        ax.imshow(simulate(rgb, kind))
        ax.set_title(label, fontsize=11)
        ax.axis("off")
    fig.suptitle(os.path.basename(path), fontsize=10)
    fig.tight_layout()
    sheet = os.path.join(out_dir, f"{stem}_check.png")
    fig.savefig(sheet)
    plt.close(fig)

    phone = im.copy()
    phone = phone.resize((phone_px, round(phone_px * im.height / im.width)), Image.LANCZOS)
    phone_path = os.path.join(out_dir, f"{stem}_phone.png")
    phone.save(phone_path)

    def ver(p):
        try:
            return metadata.version(p)
        except metadata.PackageNotFoundError:
            return None

    rec = {"tool": "check_poster", "script_version": SCRIPT_VERSION,
           "run_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
           "packages": {p: ver(p) for p in ("colorspacious", "Pillow", "numpy", "matplotlib")},
           "image": path, "image_sha256": sha256(path), "views": [v for v, _ in VIEWS],
           "cvd_model": MODEL, "phone_px": phone_px, "outputs": [sheet, phone_path]}
    meta = os.path.join(out_dir, f"{stem}_check.json")
    with open(meta, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=2, ensure_ascii=False)
    print(f"{path}\n  sheet: {sheet}\n  phone: {phone_path}  (open at 100 %)\n  provenance: {meta}")


def main():
    ap = argparse.ArgumentParser(description="Colour-blind, greyscale and phone-size check of a poster")
    ap.add_argument("images", nargs="+", help="poster PNG(s); wildcards allowed")
    ap.add_argument("--max-side", type=int, default=1200, help="downscale for the simulation (pixels)")
    ap.add_argument("--phone-px", type=int, default=390)
    a = ap.parse_args()
    paths = sorted({p for pat in a.images for p in (glob.glob(pat) or [pat])})
    for p in paths:
        if not os.path.isfile(p):
            print(f"not found: {p}", file=sys.stderr)
            continue
        check(p, a.max_side, a.phone_px)


if __name__ == "__main__":
    main()

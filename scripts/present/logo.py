"""Signature logo for posters: pick the file and make it readable on the background.

Used by poster.py (city posters, bridge map) and poster_cities.py (several cities).
Rule: on a dark background use signature.logo_dark if given; otherwise redraw the mono logo
in the ink colour. Works for every PNG layout matplotlib reads: grey, grey + alpha (LA),
RGB and RGBA. Without an alpha channel, dark pixels are taken as the logo and light ones as
the paper, so a black-on-white logo also works on a dark poster.
"""

import os

import numpy as np
from matplotlib.colors import to_rgb


def is_dark(color):
    return sum(to_rgb(color)) / 3 < 0.5


def _as_rgba(img):
    """Any PNG array from plt.imread -> float RGBA in [0, 1]."""
    a = np.asarray(img, dtype=float)
    if a.max() > 1.0:                                   # 8-bit arrays (e.g. JPEG) -> 0..1
        a = a / 255.0
    if a.ndim == 2:                                     # grey, no alpha
        grey, alpha = a, None
    elif a.shape[2] == 2:                               # grey + alpha (LA)
        grey, alpha = a[..., 0], a[..., 1]
    elif a.shape[2] == 3:                               # RGB, no alpha
        grey, alpha = a.mean(axis=2), None
    else:                                               # RGBA
        return a.copy()
    if alpha is None:                                   # no transparency: dark = logo, light = paper
        alpha = 1.0 - grey
    rgba = np.zeros(grey.shape + (4,))
    rgba[..., :3] = grey[..., None]
    rgba[..., 3] = alpha
    return rgba


def load(sig, bg, ink):
    """(RGBA array, path, how) for the poster background, or (None, path, reason)."""
    dark = is_dark(bg)
    note = ""
    if dark and sig.get("logo_dark") and not os.path.exists(sig["logo_dark"]):
        note = f"; logo_dark not found ({sig['logo_dark']}), mono logo used instead"
        sig = {k: v for k, v in sig.items() if k != "logo_dark"}
    path = sig.get("logo_dark") if dark and sig.get("logo_dark") else sig.get("logo")
    if not path:
        return None, None, "no signature.logo in the config"
    if not os.path.exists(path):
        return None, path, f"logo file not found: {path} (run from the project root)"
    import matplotlib.pyplot as plt
    img = _as_rgba(plt.imread(path))
    if dark and not sig.get("logo_dark"):
        img[..., :3] = to_rgb(ink)                      # mono logo drawn in the light ink colour
        return img, path, "mono logo tinted to the ink colour (dark background)" + note
    return img, path, ("logo_dark, as is" if dark else "as is") + note

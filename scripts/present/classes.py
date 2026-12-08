"""Class breaks for skewed centrality values (log + quantile by default)."""
import numpy as np

DEFAULT_COLORS = ["#d8d0bf", "#e6c36a", "#e09a3e", "#c4622d", "#8c3b2b", "#3d1f1a"]
DEFAULT_WIDTHS = [0.15, 0.3, 0.5, 0.8, 1.2, 1.8]


def breaks(values, cfg):
    c = cfg.get("classes") or {}
    n = int(c.get("n", 6))
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    pos = v[v > 0]
    if c.get("log", True) and len(pos):
        v = np.log10(pos)
    qs = np.linspace(0, 1, n + 1)[1:-1]
    b = np.unique(np.quantile(v, qs)) if len(v) else np.array([])
    return b, c.get("log", True)


def classify(values, b, log):
    v = np.asarray(values, dtype=float)
    if log:
        v = np.log10(np.where(v > 0, v, np.nan))
    k = np.digitize(np.nan_to_num(v, nan=-np.inf), b)
    return k.astype(int)


def colors(cfg):
    c = cfg.get("classes") or {}
    cols = c.get("colors") or DEFAULT_COLORS
    wid = c.get("widths") or DEFAULT_WIDTHS
    return cols, wid

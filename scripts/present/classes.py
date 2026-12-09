"""Class breaks for skewed centrality values (log + quantile by default).

classes.quantiles (optional) sets the cut points instead of equal shares, e.g.
[0.5, 0.75, 0.9, 0.97, 0.995] keeps the top class to the busiest 0.5 % of edges so the
corridors stand out instead of a whole city core. It needs n - 1 rising values in (0, 1).
The same breaks feed the poster, the viewer and the exports.
"""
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
    qs = c.get("quantiles")
    if qs is None:
        qs = np.linspace(0, 1, n + 1)[1:-1]
    else:
        qs = np.asarray(qs, float)
        if len(qs) != n - 1 or np.any(np.diff(qs) <= 0) or qs[0] <= 0 or qs[-1] >= 1:
            raise SystemExit(f"classes.quantiles: needs {n - 1} rising values between 0 and 1")
    b = np.unique(np.quantile(v, qs)) if len(v) else np.array([])
    return b, c.get("log", True)


def log_breaks(b, log):
    """Breaks in log10 units (for log axes), whatever classes.log is."""
    b = np.asarray(b, float)
    return b if log else np.log10(b[b > 0])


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

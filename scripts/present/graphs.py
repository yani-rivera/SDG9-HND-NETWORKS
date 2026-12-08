"""Graphs, each saved with the CSV behind it (utf-8-sig)."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

T = {"ink": "#2b2620", "muted": "#7a7266", "accent": "#c4622d"}


def set_theme(ink=None, muted=None, accent=None):
    for k, v in (("ink", ink), ("muted", muted), ("accent", accent)):
        if v:
            T[k] = v


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(T["muted"])
    ax.spines["bottom"].set_color(T["muted"])
    ax.tick_params(colors=T["ink"], labelsize=8)


def lollipop(ax, streets, top_n=15):
    d = streets.head(top_n).iloc[::-1]
    y = np.arange(len(d))
    ax.hlines(y, 0, d["btw_length_weighted"], color=T["muted"], lw=1)
    ax.plot(d["btw_length_weighted"], y, "o", color=T["accent"], ms=5)
    ax.set_yticks(y, [s[:34] for s in d["street"]], fontsize=8)
    ax.set_xlabel("Length-weighted edge betweenness (normalized)", fontsize=8, color=T["ink"])
    ax.set_title(f"Top {len(d)} corridors", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def histogram(ax, values):
    v = np.asarray(values, float)
    v = np.log10(v[v > 0])
    ax.hist(v, bins=60, color=T["accent"], alpha=0.85)
    ax.set_xlabel("log10 edge betweenness", fontsize=8, color=T["ink"])
    ax.set_ylabel("Edges", fontsize=8, color=T["ink"])
    ax.set_title("Few streets carry most shortest paths", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def by_class(ax, e, metric, cls):
    s = e.groupby(cls)[metric].sum().sort_values()
    s = s / s.sum() * 100
    ax.barh(s.index.astype(str), s.values, color=T["accent"])
    ax.set_xlabel("Share of total edge betweenness (%)", fontsize=8, color=T["ink"])
    ax.set_title("Betweenness by road class", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def gaps_bars(ax, gaps):
    z = gaps[gaps["level"] == "zone"].set_index("group")
    cols = [c for c in z.columns if c.startswith("missing_")]
    if z.empty or not cols:
        ax.axis("off")
        return
    (z[cols] * 100).plot.bar(ax=ax, color=["#8c3b2b", "#e09a3e", "#e6c36a", "#7a7266", "#3d1f1a",
                                            "#c4622d", "#d8d0bf"][:len(cols)], width=0.8)
    ax.set_ylabel("% of edges missing", fontsize=8, color=T["ink"])
    ax.set_xlabel("")
    ax.legend([c.replace("missing_", "") for c in cols], fontsize=7, frameon=False)
    ax.set_title("Where the data is thin", fontsize=10, color=T["ink"], loc="left")
    ax.tick_params(axis="x", rotation=0)
    _style(ax)


def intersections_bars(ax, xz):
    cols = [c for c in ("dead end", "name change", "2 streets", "3 streets", "4 streets", "5+ streets")
            if c in xz.columns]
    if xz is None or xz.empty or not cols:
        ax.axis("off")
        return
    d = xz.set_index("zone")[cols]
    share = d.div(d.sum(axis=1), axis=0) * 100
    pal = ["#cfc6b4", "#e6c36a", "#e09a3e", "#c4622d", "#8c3b2b", "#3d1f1a"]
    left = np.zeros(len(share))
    for c, col in zip(cols, pal[-len(cols):] if len(cols) < 6 else pal):
        ax.barh(share.index.astype(str), share[c], left=left, color=col, label=c)
        left += share[c].values
    ax.set_xlabel("% of junction points", fontsize=8, color=T["ink"])
    ax.legend(fontsize=7, frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    ax.set_title("How many streets meet", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def make_all(e, streets, gaps, cfg, out_dir, flag, prov, xz=None):
    gc = cfg.get("graphs") or {}
    m, cls = cfg["inputs"]["metric"], cfg["inputs"]["class_field"]
    rep = e[e[flag]]
    fmts = gc.get("formats", ["png", "svg"])
    items = {
        "top_corridors": (lambda ax: lollipop(ax, streets, gc.get("top_n", 15)),
                          streets.head(gc.get("top_n", 15))),
        "btw_hist": (lambda ax: histogram(ax, rep[m]), rep[["edge_id", m]]),
        "btw_by_class": (lambda ax: by_class(ax, rep, m, cls), rep.groupby(cls)[m].sum().reset_index()),
        "attr_gaps": (lambda ax: gaps_bars(ax, gaps), gaps),
    }
    if xz is not None:
        items["intersections"] = (lambda ax: intersections_bars(ax, xz), xz)
    for name, (draw, data) in items.items():
        fig, ax = plt.subplots(figsize=(6, 4), dpi=150)
        import poster as _p
        th = _p.theme(cfg.get("poster") or {})
        set_theme(th["ink"], th["muted"], th["accent"])
        fig.patch.set_facecolor(th["background"])
        ax.set_facecolor("none")
        draw(ax)
        fig.tight_layout()
        for f in fmts:
            p = os.path.join(out_dir, f"graph_{name}.{f}")
            fig.savefig(p, facecolor=fig.get_facecolor())
            prov.output(p)
        plt.close(fig)
        if gc.get("csv_alongside", True):
            p = os.path.join(out_dir, f"graph_{name}.csv")
            data.to_csv(p, index=False, encoding="utf-8-sig")
            prov.output(p)

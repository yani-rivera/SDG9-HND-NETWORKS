"""Graphs, each saved with the CSV behind it (utf-8-sig).

Colours follow the map: the class palette of the active theme (lowest -> highest). The top
class colours the main marks; the histogram colours each bar by the class it falls in, so it
doubles as the legend. The old single 'accent' is only a fallback when no palette is set.
"""
import os
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

T = {"ink": "#2b2620", "muted": "#7a7266", "accent": "#c4622d", "classes": None, "breaks": None}


def set_theme(ink=None, muted=None, accent=None, classes=None, breaks=None):
    """classes: hex list lowest -> highest (the map's palette); breaks: class breaks in the
    histogram's units (log10 when classes.log is true), as returned by classes.breaks()."""
    for k, v in (("ink", ink), ("muted", muted), ("accent", accent)):
        if v:
            T[k] = v
    T["classes"] = list(classes) if classes is not None else None
    T["breaks"] = np.asarray(breaks, float) if breaks is not None else None


SPIKE_NOTE = "{n:,} edges share one value"


def top_color():
    """The map's highest class, else the accent."""
    return T["classes"][-1] if T["classes"] else T["accent"]


def series_colors(n):
    """n colours taken from the upper part of the class palette (skips the faint low classes)."""
    pal = T["classes"]
    if not pal:
        return [T["accent"]] * n
    start = min(len(pal) // 3, max(len(pal) - n, 0))
    upper = pal[start:]
    idx = np.linspace(0, len(upper) - 1, n).round().astype(int)
    return [upper[i] for i in idx]


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(T["muted"])
    ax.spines["bottom"].set_color(T["muted"])
    ax.tick_params(colors=T["ink"], labelsize=8)


def wrap_label(s, max_chars=44, lines=2):
    """Break a long label at spaces into at most `lines` lines of max_chars; only what still does
    not fit is cut with an ellipsis. Short labels come back unchanged."""
    s = str(s)
    if len(s) <= max_chars:
        return s
    # keep a trailing "(City Name)" on one line: no-break spaces inside it
    s = re.sub(r"\(([^()]*)\)\s*$", lambda m: "(" + m.group(1).replace(" ", " ") + ")", s)
    out, rest = [], s
    while rest and len(out) < lines:
        if len(rest) <= max_chars:
            out.append(rest)
            rest = ""
            break
        cut = rest.rfind(" ", 0, max_chars + 1)
        if cut <= 0 or len(out) == lines - 1:            # last line, or one long word: cut it
            out.append(rest[:max_chars - 1].rstrip() + "…")
            rest = ""
            break
        out.append(rest[:cut])
        rest = rest[cut + 1:].lstrip()
    return "\n".join(out)


def lollipop(ax, streets, top_n=15, numbered=False, on_map=None, what="corridors",
             kind_col=None, kind_styles=None, max_chars=44, descriptive_col="name_source",
             descriptive_values=("aka",)):
    """numbered: add each street's rank, the numbers used on the map (label_style: numbers).
    on_map: ranks that have a number on the map; the others are marked '(off map)'.
    kind_col / kind_styles: optional. When given, each dot is drawn with the style of its kind
    (e.g. the bridge map's water / road / other symbols, so the chart matches the map legend);
    kind_styles maps each kind to matplotlib scatter arguments. Kinds without a style, and charts
    without kind_col (the street poster), keep the plain dot in the top class colour.
    Long labels wrap onto two lines instead of being cut. Rows whose descriptive_col is one of
    descriptive_values (the bridges' descriptive 'aka' labels) are drawn in italics, so a label
    made from the street and the water is never read as the bridge's own name."""
    d = streets.head(top_n).iloc[::-1]
    y = np.arange(len(d))
    x = d["btw_length_weighted"].values
    ax.hlines(y, 0, x, color=T["muted"], lw=1, zorder=2)
    plain = np.ones(len(d), bool)
    if kind_col and kind_styles and kind_col in d.columns:
        kinds = d[kind_col].astype(str).values
        for kind, sty in kind_styles.items():
            sel = kinds == kind
            if sel.any():
                ax.scatter(x[sel], y[sel], zorder=3, **sty)
                plain &= ~sel
    if plain.any():
        ax.plot(x[plain], y[plain], "o", color=top_color(), ms=5, zorder=3)
    names = [wrap_label(s, max_chars) for s in d["street"]]
    if numbered:
        names = [f"{name}  {len(d) - i}" + ("" if on_map is None or (len(d) - i) in on_map else " (off map)")
                 for i, name in enumerate(names)]   # rank at the axis, next to the bar
    wrapped = any("\n" in n for n in names)
    ax.set_yticks(y, names, fontsize=7 if wrapped else 8, linespacing=0.95)
    if descriptive_col and descriptive_col in d.columns:
        desc = d[descriptive_col].astype(str).isin(descriptive_values).values
        for lab, is_desc in zip(ax.get_yticklabels(), desc):
            if is_desc:
                lab.set_fontstyle("italic")
    ax.set_xlim(0, float(np.nanmax(x)) * 1.05 if len(x) and np.nanmax(x) > 0 else 1)
    ax.set_xlabel("Length-weighted edge betweenness (normalized)", fontsize=8, color=T["ink"])
    ax.set_title(f"Top {len(d)} {what}", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def histogram(ax, values, note=SPIKE_NOTE, ratio=5.0):
    """note: text for a bin far taller than the rest (ties at one value), with {n} = edges
    in it; set it to false/None to leave the spike unmarked."""
    v = np.asarray(values, float)
    v = np.log10(v[v > 0])
    counts, edges = np.histogram(v, bins=60)
    centers = (edges[:-1] + edges[1:]) / 2
    pal, b = T["classes"], T["breaks"]
    if pal and b is not None:                  # each bar in the colour of its class on the map
        cols = [pal[min(i, len(pal) - 1)] for i in np.digitize(centers, b)]
    else:
        cols = [T["accent"]] * len(centers)
    ax.bar(centers, counts, width=np.diff(edges), color=cols, linewidth=0)
    nz = counts[counts > 0]
    top = int(np.argmax(counts)) if len(counts) else 0
    if note and len(nz) > 3 and counts[top] > ratio * np.median(nz):
        ax.annotate(str(note).format(n=int(counts[top])), xy=(centers[top], counts[top]),
                    xytext=(10, -2), textcoords="offset points", ha="left", va="top",
                    fontsize=8, color=T["ink"])
    ax.set_xlabel("log10 edge betweenness", fontsize=8, color=T["ink"])
    ax.set_ylabel("Edges", fontsize=8, color=T["ink"])
    ax.set_title("Few streets carry most shortest paths", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def by_class(ax, e, metric, cls):
    s = e.groupby(cls)[metric].sum().sort_values()
    s = s / s.sum() * 100
    ax.barh(s.index.astype(str), s.values, color=top_color())
    ax.set_xlabel("Share of total edge betweenness (%)", fontsize=8, color=T["ink"])
    ax.set_title("Betweenness by road class", fontsize=10, color=T["ink"], loc="left")
    _style(ax)


def gaps_bars(ax, gaps):
    z = gaps[gaps["level"] == "zone"].set_index("group")
    cols = [c for c in z.columns if c.startswith("missing_")]
    if z.empty or not cols:
        ax.axis("off")
        return
    (z[cols] * 100).plot.bar(ax=ax, color=series_colors(len(cols)), width=0.8)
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
    left = np.zeros(len(share))
    for c, col in zip(cols, series_colors(len(cols))):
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
        "btw_hist": (lambda ax: histogram(ax, rep[m], note=gc.get("spike_note", SPIKE_NOTE)),
                     rep[["edge_id", m]]),
        "btw_by_class": (lambda ax: by_class(ax, rep, m, cls), rep.groupby(cls)[m].sum().reset_index()),
        "attr_gaps": (lambda ax: gaps_bars(ax, gaps), gaps),
    }
    if xz is not None:
        items["intersections"] = (lambda ax: intersections_bars(ax, xz), xz)
    import classes as _c
    import poster as _p
    pal, _w = _c.colors(cfg)
    th = _p.theme(cfg.get("poster") or {}, pal)
    b, _log = _c.breaks(rep[m], cfg)
    b = _c.log_breaks(b, _log)                 # the histogram axis is always log10
    for name, (draw, data) in items.items():
        fig, ax = plt.subplots(figsize=(6, 4), dpi=150)
        set_theme(th["ink"], th["muted"], th["accent"], classes=pal, breaks=b)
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

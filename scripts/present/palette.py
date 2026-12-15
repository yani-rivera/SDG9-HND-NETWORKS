"""Resolve classes.colors into a hex list, the same three forms as SDG11-TANAKA-STYLE:

    colors: ["#d8d0bf", "#e6c36a", ...]                         # hex list
    colors: custom:teal_crema                                   # from the custom library
    colors: {spec: crameri:lajolla, ramp_range: [0.1, 0.9], n: 6, reverse: true}

custom:* is read from palettes.library (the same palettes_custom.yaml the Tanaka project
uses; copy it or point to it). crameri:* needs the optional package `cmcrameri`.
The ramp is resampled to classes.n colours. The origin and a small check (lightness order,
span, contrast with the background) go into the provenance.
"""
import re

import numpy as np
import yaml
from matplotlib.colors import LinearSegmentedColormap, to_hex, to_rgb

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _lightness(hex_color):
    """CIE L* (0 = black, 100 = white) from sRGB."""
    rgb = np.array(to_rgb(hex_color))
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    y = float(lin @ [0.2126, 0.7152, 0.0722])
    return 116 * y ** (1 / 3) - 16 if y > 0.008856 else 903.3 * y


def _sample(colors, n, ramp_range=(0.0, 1.0), reverse=False):
    cm = LinearSegmentedColormap.from_list("p", list(colors))
    xs = np.linspace(ramp_range[0], ramp_range[1], n)
    out = [to_hex(cm(x)) for x in xs]
    return out[::-1] if reverse else out


def _from_library(name, library):
    with open(library, encoding="utf-8") as fh:
        lib = (yaml.safe_load(fh) or {}).get("palettes", {})
    if name not in lib:
        raise SystemExit(f"palette custom:{name} not in {library} (has: {', '.join(sorted(lib))})")
    p = lib[name]
    return p["colors"], {"source": "custom", "description": p.get("description", ""),
                         "derived_from": p.get("derived_from", ""), "library": library}


def _from_crameri(name):
    try:
        import cmcrameri.cm as cmc
        from importlib.metadata import version
    except ImportError:
        raise SystemExit("crameri:* palettes need the package 'cmcrameri' (pip install cmcrameri)")
    cm = getattr(cmc, name, None)
    if cm is None:
        raise SystemExit(f"crameri:{name} not found in cmcrameri")
    cols = [to_hex(cm(x)) for x in np.linspace(0, 1, 256)]
    return cols, {"source": "crameri", "source_version": f"cmcrameri {version('cmcrameri')}",
                  "citation": "Crameri, F. (2018). Scientific colour maps. Zenodo. "
                              "doi:10.5281/zenodo.1243862"}


def _resolve_value(value, n, cfg, poster_cfg, where):
    """Return (colors, info) for one colour spec, checked against its own background."""
    import poster as _p
    if isinstance(value, list):
        bad = [v for v in value if not HEX.match(str(v))]
        if bad:
            raise SystemExit(f"{where}: not hex colours: {bad}")
        if len(value) != n:
            raise SystemExit(f"{where} has {len(value)} entries but classes.n is {n}")
        info, colors = {"spec": "hex list in config"}, list(value)
    else:
        spec = {"spec": value} if isinstance(value, str) else dict(value)
        src, _, name = str(spec.get("spec", "")).partition(":")
        if not name:
            raise SystemExit(f"{where}: use a hex list, 'source:name' or {{spec: source:name, ...}}")
        if src == "custom":
            lib = (cfg.get("palettes") or {}).get("library", "catalogs/palettes_custom.yaml")
            base, info = _from_library(name, lib)
        elif src == "crameri":
            base, info = _from_crameri(name)
        else:
            raise SystemExit(f"{where}: unknown palette source '{src}' (custom or crameri)")
        colors = _sample(base, n, tuple(spec.get("ramp_range", (0.0, 1.0))), bool(spec.get("reverse", False)))
        info.update({"spec": spec})

    # the highest class must stand out: on a light background lightness falls from lowest
    # to highest class, on a dark one it rises
    L = [_lightness(x) for x in colors]
    bg = _lightness(_p.theme(poster_cfg, colors)["background"])
    dark = bg < 50
    steady = all(b >= a - 2 for a, b in zip(L, L[1:])) if dark else all(a >= b - 2 for a, b in zip(L, L[1:]))
    warnings = []
    if not steady:
        warnings.append(f"lightness does not {'rise' if dark else 'fall'} steadily from lowest to "
                        f"highest class ({'dark' if dark else 'light'} background)")
    if abs(L[0] - L[-1]) < 30:
        warnings.append(f"small lightness span ({abs(L[0] - L[-1]):.0f}): weak in greyscale")
    if abs(bg - L[-1]) < 40:
        warnings.append("highest class too close to the background; corridors will not stand out")
    # neighbouring classes must be easy to tell apart (CAM02-UCS distance; needs colorspacious)
    try:
        from colorspacious import deltaE
        d = [round(float(deltaE(to_rgb(a), to_rgb(b), input_space="sRGB1")), 1)
             for a, b in zip(colors, colors[1:])]
        if min(d) < float((cfg.get("classes") or {}).get("min_step", 12)):
            i = d.index(min(d))
            warnings.append(f"classes {i + 1} and {i + 2} look alike (ΔE {min(d)}); spread the colours")
        info["adjacent_deltaE"] = d
    except ImportError:
        pass
    info.update({"colors": colors, "lightness": [round(x, 1) for x in L],
                 "check": {"passed": not warnings, "warnings": warnings}})
    return colors, info


def theme_names(cfg):
    t = cfg.get("themes") or {}
    return [k for k in t if k != "default"]


def resolve(cfg, prov=None):
    """Resolve classes.colors and every entry of themes: into hex lists (in place)."""
    c = cfg.setdefault("classes", {})
    n = int(c.get("n", 6))
    record = {}
    themes = cfg.get("themes") or {}
    for name in theme_names(cfg):
        t = themes[name]
        if not t.get("colors"):
            raise SystemExit(f"themes.{name}: needs colors")
        if t.get("widths") and len(t["widths"]) != n:
            raise SystemExit(f"themes.{name}.widths has {len(t['widths'])} entries but classes.n is {n}")
        pc = dict(cfg.get("poster") or {})
        pc["theme"] = t.get("theme", "light")
        for k in ("background", "ink", "muted", "buffer", "accent"):
            if k in t:
                pc[k] = t[k]
        t["colors"], record[name] = _resolve_value(t["colors"], n, cfg, pc, f"themes.{name}.colors")
    if themes:
        default = themes.get("default") or theme_names(cfg)[0]
        if default not in themes:
            raise SystemExit(f"themes.default: '{default}' is not a theme")
        themes["default"] = default
        c["colors"] = themes[default]["colors"]
        if themes[default].get("widths"):
            c["widths"] = themes[default]["widths"]
        cfg.setdefault("poster", {})["theme"] = themes[default].get("theme", "light")
    elif c.get("colors") is not None:
        c["colors"], record["classes"] = _resolve_value(c["colors"], n, cfg, cfg.get("poster") or {},
                                                        "classes.colors")
    if prov is not None and record:
        prov.stat("palettes", record)
        for name, info in record.items():
            for w in info["check"]["warnings"]:
                prov.warn(f"palette {name}: {w}")


# --- colour specs: pick a colour from the theme and adjust it ------------------------------------
# Used for text (poster.text), theme colours (background, ink, muted, buffer, accent) and the cities
# poster. They don't make colours: they pick from the palette above and make them lighter or darker.

def resolve_color(v, ink, muted, bg, palette=None, light=None, what="text colour"):
    """A colour spec -> a colour. Forms:
        ink | muted | background            the theme colours
        palette:N                           the Nth colour of the theme palette (1 = first, -1 = last)
        "#rrggbb" or any matplotlib colour
        {from: <spec>, lighter: 0.3}        mixed 30 % toward white (darker: toward black)
        {light: <spec>, dark: <spec>}       one per background (light or dark)
    light: whether the background is light (default: from bg)."""
    from matplotlib.colors import is_color_like
    if isinstance(v, dict):
        if "light" in v or "dark" in v:
            if light is None:
                light = bg is None or sum(to_rgb(bg)) / 3 >= 0.5
            return resolve_color(v.get("light" if light else "dark") or "ink", ink, muted, bg, palette, light, what)
        base = resolve_color(v.get("from", v.get("color", "ink")), ink, muted, bg, palette, light, what)
        c = np.array(to_rgb(base))
        if v.get("lighter"):
            c = c + (1 - c) * float(v["lighter"])
        if v.get("darker"):
            c = c * (1 - float(v["darker"]))
        return to_hex(np.clip(c, 0, 1))
    s_ = str(v).strip()
    if s_ in ("ink", "muted", "background"):
        out = {"ink": ink, "muted": muted, "background": bg}[s_]
        if out is None:
            raise SystemExit(f"{what}: '{s_}' cannot be used here (use a colour or palette:N)")
        return out
    if s_.startswith("palette:"):
        if not palette:
            raise SystemExit(f"{what}: {s_} needs the theme palette (classes.colors)")
        try:
            i = int(s_.split(":", 1)[1])
            return list(palette)[i - 1 if i > 0 else i]
        except (ValueError, IndexError):
            raise SystemExit(f"{what}: {s_} is not in a palette of {len(palette)} colours (1..{len(palette)} or -1..-{len(palette)})")
    if not is_color_like(s_):
        raise SystemExit(f"{what}: {v!r} is not a colour (ink, muted, palette:N, '#rrggbb', "
                         "{from, lighter|darker} or {light, dark})")
    return s_

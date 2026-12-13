#!/usr/bin/env python3
"""
weights.py
==========
Composite per-edge weights, per the toolkit spec (Urban Accessibility &
Network Criticality Toolkit design doc, section 1).

Routing cost is multi-criteria, not a single dimension. Each edge carries raw
attribute columns (the parameter CSV: param1...paramN); this module turns
those into ONE additive number -- the composite weight -- that the router
minimizes on top of base cost. Base cost (distance/time) is netcore's job,
computed from the network itself; this module does NOT touch it. This
module's whole output is the EXTRA weight, config-driven and validated.

    composite_weight = combine( coef_i * normalize(param_i) for each configured param )

Data flow (per the spec): weights.py writes weighted edges -> netcore routes
over the weight column. Concretely: this module reads the parameter CSV and
writes a CSV with a 'composite_weight' column -- the exact input shape
merge_weighted_gpkg.py already expects. weights -> merge -> netcore is the
real chain; this module does not touch geometry.

Design rules enforced here (from the spec):
  - Additive, per-edge only. Nothing here is a whole-path property (those
    belong in compare.py's path metrics -- ratios, totals, crime-per-km).
  - Base cost fallback: no parameters configured/mapped -> composite_weight
    degrades to just the epsilon floor (effectively base-only routing once
    netcore adds it to time). The module never fails for lack of factors.
  - Penalty semantics: normalized value 0 = no penalty, 1 = full penalty. A
    factor's influence ceiling is its coefficient, not the data.
  - Non-negativity for Dijkstra: coefficients must be >= 0 and normalized
    factors must land in [0,1]. Epsilon is a SNAP threshold by default:
    composite < epsilon becomes exactly 0.0 (no-penalty edges cost exactly
    their travel time; float dust can't destabilize tie-breaks). Set
    "positivity_floor": true to restore the old strictly-positive floor --
    only needed when routing on the weight column ALONE, where zero-weight
    edges are free travel.
  - Per-parameter enabled: true/false. A disabled parameter is skipped
    entirely -- no contribution, no hard_exclude, no on_missing failure,
    even if its column doesn't exist yet. Absent flag means enabled.
  - Fail-fast: unmapped/typo'd parameter names, missing values under
    on_missing='fail', and out-of-range normalized values all raise loudly.
    Nothing silently drops.

Config shape:
  "weights": {
    "params_path": "path/to/parameter_edges.csv",
    "output_path": "path/to/weighted_params.csv",
    "key_cols": ["u", "v", "edge_key"],   # join key -- must match the edges
                                           # gpkg's join key (same as merge's)
    "combination_mode": "weighted_sum",   # or "multiplicative"
    "epsilon": 1e-6,                      # snap threshold (see design rules)
    "positivity_floor": false,            # true = old +epsilon floor
    "weight_col": "composite_weight",     # output column name (matches
                                           # merge_weighted_gpkg.py's default)
    "parameters": {
      "param1": {"enabled": true, "label": "paid",  "coef": 0.3, "normalize": "none",   "on_missing": "zero"},
      "param2": {"enabled": true, "label": "crime", "coef": 0.5, "normalize": "minmax", "on_missing": "fail"}
    }
  }

normalize options: 'none' (already 0/1 or pre-scaled, pass through),
'minmax' (min-max scale to [0,1] over the dataset), 'minmax_capped' (cap at
a percentile -- default 95th -- before min-max, for outlier-heavy factors
like crime; set 'cap_percentile' per-param), 'quantile' (rank-based to
[0,1]). on_missing: 'fail' (raise, loud) or 'zero' (treat missing as no
penalty). direction: 'higher_is_worse' (default -- e.g. toll price, crime:
a higher raw value normalizes toward more penalty) or 'lower_is_worse' (a
LOW raw value is the bad direction -- e.g. road quality, capacity: flips
the normalized value after scaling, before the coefficient is applied).
Penalty semantics stay consistent either way: 1 = full penalty, 0 = none.

Usage:
  python weights.py --config config/criticality_config.json
  python weights.py --params param_edges.csv --out weighted.csv --config config/criticality_config.json
"""
from __future__ import annotations
import argparse
import json
import os

import pandas as pd

__all__ = ["compute_weights", "validate_config", "validate_weights", "load_config"]


def load_config(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _section(cfg):
    return dict((cfg or {}).get("weights") or cfg or {})


# ===========================================================================
# Validation (fail-fast, at config load and after computing)
# ===========================================================================
def validate_config(cfg):
    """Pre-checks against the config alone, before touching any data.
    Typos and bad coefficients fail loudly here, before a single row is read."""
    w = _section(cfg)
    mode = w.get("combination_mode", "weighted_sum")
    if mode not in ("weighted_sum", "multiplicative"):
        raise ValueError(f"combination_mode must be 'weighted_sum' or "
                         f"'multiplicative', got '{mode}'")

    eps = w.get("epsilon", 1e-6)
    if not isinstance(eps, (int, float)) or eps < 0:
        raise ValueError(f"epsilon must be a number >= 0, got {eps!r}")

    params = w.get("parameters", {})
    if not params:
        print("[weights] note: no parameters configured -- composite_weight "
             "will just be the epsilon floor (base-only routing once "
             "netcore adds it to time)")

    for pname, spec in params.items():
        enabled = spec.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"parameter '{pname}': enabled must be true or "
                             f"false (boolean), got {enabled!r}")
        if not enabled:
            # a disabled parameter is exempt from every other check -- it may
            # be half-configured (e.g. toll before its column exists) without
            # blocking the run; it just must not lie about being a boolean
            continue
        coef = spec.get("coef")
        if coef is None or not isinstance(coef, (int, float)) or coef < 0:
            raise ValueError(f"parameter '{pname}': coef must be numeric "
                             f">= 0 (Dijkstra guard), got {coef!r}")
        norm = spec.get("normalize", "none")
        if norm not in ("none", "minmax", "minmax_capped", "quantile"):
            raise ValueError(f"parameter '{pname}': normalize '{norm}' not "
                             f"recognized (none/minmax/minmax_capped/quantile)")
        on_missing = spec.get("on_missing", "fail")
        if on_missing not in ("fail", "zero"):
            raise ValueError(f"parameter '{pname}': on_missing must be "
                             f"'fail' or 'zero', got '{on_missing}'")
        direction = spec.get("direction", "higher_is_worse")
        if direction not in ("higher_is_worse", "lower_is_worse"):
            raise ValueError(f"parameter '{pname}': direction must be "
                             f"'higher_is_worse' or 'lower_is_worse', "
                             f"got '{direction}'")
        hex_at = spec.get("hard_exclude_at")
        hex_pen = spec.get("hard_exclude_penalty")
        if hex_at is not None or hex_pen is not None:
            if hex_at is None or hex_pen is None:
                raise ValueError(f"parameter '{pname}': hard_exclude_at and "
                                 f"hard_exclude_penalty must be set together "
                                 f"(got hard_exclude_at={hex_at!r}, "
                                 f"hard_exclude_penalty={hex_pen!r})")
            if not isinstance(hex_at, (int, float)):
                raise ValueError(f"parameter '{pname}': hard_exclude_at must "
                                 f"be numeric, got {hex_at!r}")
            if not isinstance(hex_pen, (int, float)) or hex_pen <= 0:
                raise ValueError(f"parameter '{pname}': hard_exclude_penalty "
                                 f"must be numeric > 0, got {hex_pen!r}")
    return True


def validate_weights(df, weight_col="composite_weight"):
    """Final guard on the computed output: min(weight) >= 0 (zeros are legal
    -- Dijkstra requires non-negative, not strictly positive), no NaN/inf.
    Failures name the offending rows."""
    if weight_col not in df.columns:
        raise KeyError(f"compute_weights did not produce a '{weight_col}' column")
    w = pd.to_numeric(df[weight_col], errors="coerce")
    bad_nan = df.index[w.isna() | ~w.apply(lambda x: x == x and abs(x) != float("inf"))].tolist()
    if bad_nan:
        raise ValueError(f"{weight_col} has NaN/inf on {len(bad_nan)} rows, "
                         f"first few: {bad_nan[:5]}")
    neg = df.index[w < 0].tolist()
    if neg:
        raise ValueError(f"{weight_col} has negative values on {len(neg)} rows "
                         f"(violates Dijkstra non-negativity), first few: {neg[:5]}")
    return True


# ===========================================================================
# Normalization
# ===========================================================================
def _normalize(series, method, cap_percentile=95):
    s = pd.to_numeric(series, errors="coerce")
    if method == "none":
        return s
    if method == "minmax":
        lo, hi = s.min(), s.max()
        if hi == lo:
            return pd.Series(0.0, index=s.index)  # no discrimination in the data -> no penalty
        return (s - lo) / (hi - lo)
    if method == "minmax_capped":
        cap = s.quantile(cap_percentile / 100.0)
        capped = s.clip(upper=cap)
        lo, hi = capped.min(), capped.max()
        if hi == lo:
            return pd.Series(0.0, index=s.index)
        return (capped - lo) / (hi - lo)
    if method == "quantile":
        return s.rank(pct=True)
    raise ValueError(f"unknown normalize method '{method}'")


# ===========================================================================
# Core: compute_weights(params_df, config) -> weighted DataFrame
# ===========================================================================
def compute_weights(params_df, cfg):
    """Combine configured parameters into one additive composite_weight
    column. Raw params AND their normalized [0,1] forms are retained on the
    returned DataFrame for downstream path-metric reporting (compare.py) --
    this module doesn't discard the facts, only adds a computed summary."""
    w = _section(cfg)
    mode = w.get("combination_mode", "weighted_sum")
    eps = float(w.get("epsilon", 1e-6))
    weight_col = w.get("weight_col", "composite_weight")
    params_cfg = w.get("parameters", {})

    df = params_df.copy()
    resolved = {}
    contributions = {}
    disabled = []

    for pname, spec in params_cfg.items():
        if not spec.get("enabled", True):
            # skipped ENTIRELY: no contribution, no hard_exclude, no
            # on_missing failure, no _norm_ column -- and checked BEFORE the
            # column-existence guard, so a disabled parameter whose column
            # doesn't exist yet (param_toll pre-data) can't abort the run
            disabled.append(spec.get("label", pname))
            resolved[pname] = {"label": spec.get("label", pname),
                               "enabled": False}
            continue
        if pname not in df.columns:
            raise KeyError(f"configured parameter '{pname}' not found in "
                           f"params CSV; available: {list(df.columns)}")
        label = spec.get("label", pname)
        coef = float(spec["coef"])
        norm_method = spec.get("normalize", "none")
        on_missing = spec.get("on_missing", "fail")
        cap_pct = spec.get("cap_percentile", 95)

        raw = pd.to_numeric(df[pname], errors="coerce")
        n_missing = int(raw.isna().sum())
        if n_missing:
            if on_missing == "fail":
                bad = df.index[raw.isna()].tolist()[:5]
                raise ValueError(f"parameter '{pname}' ({label}) has "
                                 f"{n_missing} missing/unparseable values; "
                                 f"on_missing='fail'; first offending rows: {bad}")
            raw = raw.fillna(0.0)  # on_missing='zero': treat as no penalty

        normed = _normalize(raw, norm_method, cap_pct)
        out_of_range = normed.index[(normed.isna()) | (normed < 0) | (normed > 1)]
        if len(out_of_range):
            raise ValueError(f"parameter '{pname}' ({label}) normalized "
                             f"values out of [0,1] or NaN after "
                             f"'{norm_method}' normalization; first "
                             f"offending rows: {out_of_range.tolist()[:5]}")

        direction = spec.get("direction", "higher_is_worse")
        if direction == "lower_is_worse":
            # penalty semantics are always "1 = full penalty" -- for a factor
            # where LOW raw values are bad (e.g. road quality, capacity),
            # flip after normalizing so a low raw value still lands near 1.
            normed = 1.0 - normed

        contribution = coef * normed

        hex_at = spec.get("hard_exclude_at")
        hex_pen = spec.get("hard_exclude_penalty")
        n_excluded = 0
        if hex_at is not None:
            # threshold applies to the RAW judgment value (e.g. the 0/0.5/1
            # score as given), not the post-direction-flip normalized one --
            # this is "how bad did the data say this edge is," independent
            # of how direction/normalize reshaped it downstream.
            excl_mask = raw >= hex_at
            n_excluded = int(excl_mask.sum())
            if n_excluded:
                contribution = contribution.where(~excl_mask, hex_pen)

        contributions[label] = contribution
        if hex_at is not None:
            print(f"[weights] '{label}': {n_excluded} edges hard-excluded "
                 f"(raw >= {hex_at}) -> penalty {hex_pen} instead of "
                 f"coef-scaled contribution")
        df[f"_norm_{label}"] = normed
        resolved[pname] = {"label": label, "coef": coef,
                           "normalize": norm_method, "on_missing": on_missing,
                           "direction": direction,
                           "hard_exclude_at": hex_at, "hard_exclude_penalty": hex_pen,
                           "n_hard_excluded": n_excluded}

    if not contributions:
        composite = pd.Series(0.0, index=df.index)
    elif mode == "weighted_sum":
        composite = sum(contributions.values())
    else:  # multiplicative -- validated to be one of the two allowed modes
        composite = pd.Series(1.0, index=df.index)
        for c in contributions.values():
            composite = composite * (1.0 + c)
        composite = composite - 1.0   # normalize so "no penalty" -> 0, same baseline as weighted_sum

    composite = composite.clip(lower=0.0)   # non-negativity belt-and-braces

    # epsilon semantics -- two modes, chosen by weights.positivity_floor:
    #
    #   false (default): SNAP. composite < epsilon is set to exactly 0.0 --
    #     "no penalty" edges cost exactly their travel time, and float dust
    #     from normalization arithmetic (1e-17s that make identical routes
    #     compare unequally, unstable tie-breaks) is eliminated. Safe for
    #     the toolkit's routing: cost = time + weight and time > 0 always,
    #     and netcore's validate_net requires only non-negative + finite
    #     (zeros are legal for Dijkstra).
    #
    #   true: FLOOR (the previous behavior). composite = clip + epsilon,
    #     strictly positive everywhere. Only needed when routing on the
    #     weight column ALONE (cost_attr='weight'), where zero-weight edges
    #     are free travel and create degenerate equal-cost path ties.
    if w.get("positivity_floor", False):
        composite = composite + eps
        print(f"[weights] positivity_floor: epsilon {eps} added to every "
             f"edge (weight-only routing mode)")
    elif eps > 0:
        dust = composite < eps
        n_snap = int((dust & (composite > 0.0)).sum())
        composite = composite.where(~dust, 0.0)
        if n_snap:
            print(f"[weights] snapped {n_snap} near-zero composites "
                 f"(w < {eps}) to exactly 0.0")
    df[weight_col] = composite

    if disabled:
        print(f"[weights] skipped (disabled): {', '.join(disabled)}")
    if not contributions:
        print("[weights] warning: no enabled parameters contributed -- "
             "composite is 0 everywhere (base-only routing once netcore "
             "adds it to time)")
    print(f"[weights] resolved mapping ({mode}, epsilon={eps}):")
    print(json.dumps(resolved, indent=2))
    return df, resolved


# ===========================================================================
# CLI
# ===========================================================================
def apply_cli(cfg, a):
    w = cfg.setdefault("weights", {})
    if a.params:  w["params_path"] = a.params
    if a.out:     w["output_path"] = a.out
    if a.mode:    w["combination_mode"] = a.mode
    if a.epsilon is not None: w["epsilon"] = a.epsilon
    if a.weight_col: w["weight_col"] = a.weight_col
    if a.key_cols: w["key_cols"] = a.key_cols.split(",")
    return cfg


def main():
    ap = argparse.ArgumentParser(
        description="Compute composite per-edge weights from a parameter CSV + config.")
    ap.add_argument("--config", required=True, help="path to JSON config with a 'weights' section")
    ap.add_argument("--params", help="override weights.params_path")
    ap.add_argument("--out", help="override weights.output_path")
    ap.add_argument("--mode", choices=["weighted_sum", "multiplicative"])
    ap.add_argument("--epsilon", type=float)
    ap.add_argument("--weight_col", help="output weight column name (default composite_weight)")
    ap.add_argument("--key_cols", help="comma-separated join key columns (default u,v,edge_key)")
    a = ap.parse_args()

    cfg = apply_cli(load_config(a.config), a)
    validate_config(cfg)

    w = _section(cfg)
    params_path = w.get("params_path")
    output_path = w.get("output_path")
    weight_col = w.get("weight_col", "composite_weight")
    if not (params_path and output_path):
        ap.error("weights.params_path and weights.output_path are required "
                 "(directly in config or via --params/--out)")

    params_df = pd.read_csv(params_path, dtype=str)
    print(f"[weights] {len(params_df)} rows read from {params_path}")

    weighted_df, resolved = compute_weights(params_df, cfg)
    validate_weights(weighted_df, weight_col=weight_col)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    weighted_df.to_csv(output_path, index=False)
    print(f"[weights] wrote {len(weighted_df)} rows -> {output_path}")
    print(f"[weights] '{weight_col}' range: "
          f"[{weighted_df[weight_col].min():.6g}, {weighted_df[weight_col].max():.6g}]")


if __name__ == "__main__":
    main()

"""Metrics for campaigns: hit curves, area under them, experiments-to-recall, and uncertainty calibration."""

from __future__ import annotations

import numpy as np
from scipy import stats

from .campaign import Trace


def hit_fraction(trace: Trace) -> np.ndarray:
    return np.asarray(trace.hits, dtype=float) / trace.n_hits_total


def curve_auc(trace: Trace) -> float:
    """Area under hits-found-fraction vs experiments-run, from the end of the seed set to pool exhaustion,
    normalised by the x-range: 1.0 = every hit found immediately, ~(random) = hits arrive in proportion."""
    x = np.asarray(trace.experiments, dtype=float)
    y = hit_fraction(trace)
    return float(np.trapezoid(y, x) / (x[-1] - x[0]))


def experiments_to_recall(trace: Trace, fraction: float) -> int:
    """Smallest number of experiments run (counted at batch ends, seed set included) with >= fraction of hits."""
    need = fraction * trace.n_hits_total - 1e-9
    for n, h in zip(trace.experiments, trace.hits):
        if h >= need:
            return int(n)
    return int(trace.experiments[-1])


def hits_at_budget(trace: Trace, budget: int) -> float:
    """Fraction of hits found after ``budget`` experiments (nearest batch end not above the budget)."""
    j = max(i for i, n in enumerate(trace.experiments) if n <= budget)
    return trace.hits[j] / trace.n_hits_total


def mean_ci(values, level: float = 0.95) -> tuple[float, float, float]:
    """Mean and t-interval over independent runs (seeds)."""
    v = np.asarray(values, dtype=float)
    m = float(v.mean())
    if len(v) < 2:
        return m, m, m
    half = float(stats.t.ppf(0.5 + level / 2, len(v) - 1) * v.std(ddof=1) / np.sqrt(len(v)))
    return m, m - half, m + half


def oracle_curve(trace: Trace, hit_flags_seedhits: int) -> np.ndarray:
    """Hit fraction of a clairvoyant proposer given the same seed set (reference line, not a strategy)."""
    x = np.asarray(trace.experiments)
    found = np.minimum(trace.n_hits_total, hit_flags_seedhits + (x - x[0]))
    return found / trace.n_hits_total


def calibration_summary(predictions: list[dict], *, picked_only: bool = False, rounds: tuple[int, int] | None = None) -> dict:
    """Predicted vs actual error for one campaign's per-round predictions over untested pairs.

    z = (truth - mean) / sd. A calibrated model has coverage68 ~ 0.68, coverage95 ~ 0.95, mean z^2 ~ 1.
    """
    mu, sd, y = [], [], []
    for p in predictions:
        if rounds is not None and not (rounds[0] <= p["round"] < rounds[1]):
            continue
        sel = p["picked"] if picked_only else np.ones_like(p["picked"], dtype=bool)
        mu.append(p["mu"][sel]); sd.append(p["sigma"][sel]); y.append(p["y"][sel])
    if not mu:
        return {}
    mu, sd, y = map(np.concatenate, (mu, sd, y))
    err = y - mu
    z = err / sd
    rho = stats.spearmanr(sd, np.abs(err)).statistic if len(y) > 2 and np.ptp(sd) > 0 else float("nan")
    return {
        "n": int(len(y)),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "mean_sd": float(sd.mean()),
        "coverage68": float(np.mean(np.abs(z) <= 1.0)),
        "coverage95": float(np.mean(np.abs(z) <= 1.96)),
        "mean_z2": float(np.mean(z ** 2)),
        "spearman_sd_abs_err": float(rho),
        "spearman_mu_y": float(stats.spearmanr(mu, y).statistic) if len(y) > 2 else float("nan"),
    }


def reliability_table(predictions: list[dict], n_bins: int = 5) -> list[dict]:
    """Bin untested-pair predictions by predicted sd; compare with the RMS actual error in each bin."""
    sd = np.concatenate([p["sigma"] for p in predictions])
    err = np.concatenate([p["y"] - p["mu"] for p in predictions])
    edges = np.quantile(sd, np.linspace(0, 1, n_bins + 1))
    rows = []
    for i in range(n_bins):
        hi = edges[i + 1] if i < n_bins - 1 else np.inf
        m = (sd >= edges[i]) & (sd < hi)
        if m.sum():
            rows.append({"bin": i, "n": int(m.sum()), "pred_sd": float(sd[m].mean()),
                         "rms_error": float(np.sqrt(np.mean(err[m] ** 2)))})
    return rows

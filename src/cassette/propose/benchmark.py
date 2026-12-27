"""Reproduce the retrospective benchmark and write CSV/JSON/PNG results.

PROTOCOL below is fixed before any reported run. Development used seeds >= 1000 and a handful of campaigns;
reported results use seeds 0..N-1 and the settings here unchanged.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import metrics as M
from .campaign import Trace, run_campaign
from .data import PairScreen
from .objectives import DEFINITIONS
from .strategies import default_strategies, variant_strategies

PROTOCOL = {
    "n_seed_pairs": 10,
    "batch_size": 5,
    "n_seeds": 30,
    "hit_definition": "top quartile (>= 75th percentile) of the pool, per objective",
    "primary_objective": "interaction",
    "sensitivity_objective": "magnitude",
    "primary_strategies": ["random", "top_singles", "model_exploit", "model_ucb"],
    "model": "gp (constant*RBF + constant*linear + white), standardised features, normalised target",
    "ucb_kappa": 1.0,
    "recall_levels": [0.5, 0.8],
    "budgets": [20, 30, 50, 75],
    "ci": "95% t-interval over seeds",
}
BUDGETS = PROTOCOL["budgets"]


def _one(args) -> tuple[Trace, dict]:
    screen, strategy, objective, seed, n_seed, batch = args
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    t0 = time.time()
    tr = run_campaign(screen, strategy, objective, seed, n_seed=n_seed, batch_size=batch, record_predictions=True)
    return tr, {"seconds": time.time() - t0}


def run_all(screen: PairScreen, strategies, objectives, seeds, *, n_seed: int, batch: int, workers: int | None = None):
    jobs = [(screen, s, o, sd, n_seed, batch) for o in objectives for s in strategies for sd in seeds]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        return [_one(j)[0] for j in jobs]
    with ProcessPoolExecutor(workers) as ex:
        return [r[0] for r in ex.map(_one, jobs, chunksize=1)]


def summarise(traces: list[Trace]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-run metrics and the hit curves (mean fraction at each experiment count)."""
    # seed-set hits (identical across strategies for a seed) feed the oracle reference
    rows, curves = [], []
    for t in traces:
        row = {"objective": t.objective, "strategy": t.strategy, "seed": t.seed, "n_hits": t.n_hits_total,
               "auc": M.curve_auc(t), "to50": M.experiments_to_recall(t, 0.5), "to80": M.experiments_to_recall(t, 0.8)}
        for b in BUDGETS:
            row[f"hits@{b}"] = M.hits_at_budget(t, b)
        rows.append(row)
        f = M.hit_fraction(t)
        for n, v in zip(t.experiments, f):
            curves.append({"objective": t.objective, "strategy": t.strategy, "seed": t.seed, "experiments": n, "hit_fraction": v})
        # oracle (clairvoyant) reference with the same seed set
        if t.strategy == "random":
            of = M.oracle_curve(t, t.hits[0])
            ot = Trace("oracle", t.objective, t.seed, t.n_seed, t.batch_size, t.n_hits_total, t.experiments, [int(round(v * t.n_hits_total)) for v in of])
            rows.append({"objective": t.objective, "strategy": "oracle", "seed": t.seed, "n_hits": t.n_hits_total,
                         "auc": M.curve_auc(ot), "to50": M.experiments_to_recall(ot, 0.5), "to80": M.experiments_to_recall(ot, 0.8),
                         **{f"hits@{b}": M.hits_at_budget(ot, b) for b in BUDGETS}})
            for n, v in zip(t.experiments, of):
                curves.append({"objective": t.objective, "strategy": "oracle", "seed": t.seed, "experiments": n, "hit_fraction": v})
    return pd.DataFrame(rows), pd.DataFrame(curves)


METRICS = ["auc", "to50", "to80"] + [f"hits@{b}" for b in BUDGETS]


def aggregate(runs: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (obj, strat), g in runs.groupby(["objective", "strategy"], sort=False):
        row = {"objective": obj, "strategy": strat, "n_seeds": len(g)}
        for m in METRICS:
            mean, lo, hi = M.mean_ci(g[m])
            row[m], row[f"{m}_lo"], row[f"{m}_hi"] = mean, lo, hi
        out.append(row)
    return pd.DataFrame(out)


def paired_differences(runs: pd.DataFrame, pairs: list[tuple[str, str]]) -> pd.DataFrame:
    """Per-seed differences (a - b) in each metric with a 95% interval and win fraction."""
    out = []
    for obj, go in runs.groupby("objective"):
        piv = {m: go.pivot(index="seed", columns="strategy", values=m) for m in METRICS}
        for a, b in pairs:
            if a not in piv["auc"] or b not in piv["auc"]:
                continue
            row = {"objective": obj, "a": a, "b": b}
            for m in METRICS:
                d = (piv[m][a] - piv[m][b]).dropna()
                mean, lo, hi = M.mean_ci(d)
                row[f"{m}_diff"], row[f"{m}_lo"], row[f"{m}_hi"] = mean, lo, hi
                better = (d > 0) if m in ("auc",) or m.startswith("hits@") else (d < 0)
                row[f"{m}_a_better_frac"] = float(better.mean())
            out.append(row)
    return pd.DataFrame(out)


def calibration(traces: list[Trace]) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, rel = [], []
    by = {}
    for t in traces:
        if t.predictions:
            by.setdefault((t.objective, t.strategy), []).append(t)
    for (obj, strat), ts in by.items():
        for label, kw in [("all_untested", {}), ("picked_batches", {"picked_only": True}),
                          ("early_rounds(<35 tested)", {"rounds": (0, 5)}), ("late_rounds", {"rounds": (5, 10**6)})]:
            per = [M.calibration_summary(t.predictions, **kw) for t in ts]
            per = [p for p in per if p]
            if not per:
                continue
            row = {"objective": obj, "strategy": strat, "subset": label}
            for k in per[0]:
                vals = [p[k] for p in per if np.isfinite(p[k])]
                row[k] = float(np.mean(vals)) if vals else float("nan")
                if k not in ("n",):
                    row[k + "_ci"] = M.mean_ci(vals)[2] - row[k] if len(vals) > 1 else float("nan")
            rows.append(row)
        allp = [p for t in ts for p in t.predictions]
        for r in M.reliability_table(allp):
            rel.append({"objective": obj, "strategy": strat, **r})
    return pd.DataFrame(rows), pd.DataFrame(rel)


def plot(agg: pd.DataFrame, curves: pd.DataFrame, rel: pd.DataFrame, calib: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {"random": "#7f7f7f", "top_singles": "#d95f02", "model_exploit": "#1b9e77", "model_ucb": "#7570b3",
              "oracle": "#000000"}
    labels = {"random": "1 Random", "top_singles": "2 Top singles (greedy)", "model_exploit": "3 GP exploit",
              "model_ucb": "4 GP + UCB", "oracle": "Oracle (reference)"}
    show = ["random", "top_singles", "model_exploit", "model_ucb", "oracle"]
    fig, ax = plt.subplots(2, 2, figsize=(12, 9))
    for a, obj, title in [(ax[0, 0], "interaction", "A. Primary: interaction strength hits"),
                          (ax[0, 1], "magnitude", "B. Sensitivity: effect-magnitude hits")]:
        c = curves[curves.objective == obj]
        for s in show:
            g = c[c.strategy == s].groupby("experiments").hit_fraction
            m, sd, n = g.mean(), g.std(), g.count()
            half = 1.96 * sd / np.sqrt(n)
            a.plot(m.index, m.values, color=colors[s], label=labels[s], lw=2.2 if s == "model_ucb" else 1.6,
                   ls="--" if s == "oracle" else "-")
            if s != "oracle":
                a.fill_between(m.index, (m - half).values, (m + half).values, color=colors[s], alpha=0.15, lw=0)
        a.set_xlabel("experiments run (including 10 seed pairs)")
        a.set_ylabel("fraction of hits found")
        a.set_title(title, loc="left", fontsize=11)
        a.grid(alpha=0.25)
        a.set_xlim(10, c.experiments.max()); a.set_ylim(0, 1.02)
    ax[0, 0].legend(loc="lower right", fontsize=9, frameon=False)

    a = ax[1, 0]
    for j, obj in enumerate(["interaction", "magnitude"]):
        for i, s in enumerate(["random", "top_singles", "model_exploit", "model_ucb"]):
            r = agg[(agg.objective == obj) & (agg.strategy == s)].iloc[0]
            y = j * 5 + (3 - i)
            a.errorbar(r.auc, y, xerr=[[r.auc - r.auc_lo], [r.auc_hi - r.auc]], fmt="o", color=colors[s], capsize=3)
            a.text(r.auc_hi + 0.004, y, f"{r.auc:.3f}", va="center", fontsize=8)
    a.text(0.995, 0.02, "interaction (primary)", transform=a.transAxes, ha="right", fontsize=9, weight="bold")
    a.text(0.995, 0.52, "magnitude (sensitivity)", transform=a.transAxes, ha="right", fontsize=9, weight="bold")
    o = agg[(agg.objective == "interaction") & (agg.strategy == "oracle")]
    if len(o):
        a.axvline(o.iloc[0].auc, color="k", ls=":", lw=0.8)
        a.text(o.iloc[0].auc, 8.7, " oracle", fontsize=8, ha="right")
    a.set_yticks([3, 2, 1, 0, 8, 7, 6, 5])
    a.set_yticklabels([labels[s] for s in ["random", "top_singles", "model_exploit", "model_ucb"]] * 2, fontsize=8)
    a.axhline(4, color="k", lw=0.5)
    a.set_xlabel("normalised area under hit curve (mean, 95% interval over seeds)")
    a.set_title("C. Area under the hit curve (1 = all hits found at once)", loc="left", fontsize=10)
    a.grid(alpha=0.25, axis="x")

    a = ax[1, 1]
    r = rel[(rel.objective == "interaction") & (rel.strategy == "model_ucb")]
    if len(r):
        lim = max(r.pred_sd.max(), r.rms_error.max()) * 1.15
        a.plot([0, lim], [0, lim], "k:", lw=1, label="perfectly calibrated")
        a.plot(r.pred_sd, r.rms_error, "o-", color=colors["model_ucb"], label="GP+UCB, untested pairs")
        a.set_xlim(0, lim); a.set_ylim(0, lim)
        cs = calib[(calib.objective == "interaction") & (calib.strategy == "model_ucb") & (calib.subset == "all_untested")]
        if len(cs):
            cs = cs.iloc[0]
            a.text(0.03, 0.97, f"68% interval covers {cs.coverage68:.0%}\n95% interval covers {cs.coverage95:.0%}\n"
                   f"rank corr(sd, |error|) = {cs.spearman_sd_abs_err:.2f}", transform=a.transAxes, va="top", fontsize=9)
        a.legend(loc="lower right", fontsize=9, frameon=False)
    a.set_xlabel("predicted sd (binned by quintile)"); a.set_ylabel("RMS actual error")
    a.set_title("D. Strategy 4 uncertainty calibration (interaction objective)", loc="left", fontsize=10)
    a.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def run_benchmark(screen: PairScreen, out_dir: str | Path, *, n_seeds: int | None = None, workers: int | None = None,
                  include_variants: bool = True) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    n_seeds = n_seeds or PROTOCOL["n_seeds"]
    seeds = list(range(n_seeds))
    strategies = default_strategies() + (variant_strategies() if include_variants else [])
    t0 = time.time()
    traces = run_all(screen, strategies, ["interaction", "magnitude"], seeds, n_seed=PROTOCOL["n_seed_pairs"],
                     batch=PROTOCOL["batch_size"], workers=workers)
    runs, curves = summarise(traces)
    agg = aggregate(runs)
    comparisons = [("model_ucb", "random"), ("model_ucb", "top_singles"), ("model_ucb", "model_exploit"),
                   ("model_exploit", "random"), ("model_exploit", "top_singles"), ("top_singles", "random"),
                   ("model_ucb", "oracle")]
    diffs = paired_differences(runs, comparisons)
    calib, rel = calibration(traces)
    curve_mean = curves.groupby(["objective", "strategy", "experiments"]).hit_fraction.agg(["mean", "std", "count"]).reset_index()
    runs.to_csv(out / "runs.csv", index=False)
    agg.to_csv(out / "summary.csv", index=False)
    diffs.to_csv(out / "paired_differences.csv", index=False)
    curve_mean.to_csv(out / "hit_curves.csv", index=False)
    calib.to_csv(out / "calibration.csv", index=False)
    rel.to_csv(out / "calibration_reliability.csv", index=False)
    plot(agg, curves, rel, calib, out / "benchmark_norman2019.png")
    values = {o: {"n_hits": int(runs[runs.objective == o].n_hits.iloc[0])} for o in ("interaction", "magnitude")}
    meta = {"protocol": PROTOCOL, "definitions": DEFINITIONS, "dataset": screen.name, "n_pool_pairs": screen.n_pairs,
            "n_single_genes": len(screen.single_genes), "n_panel_genes": len(screen.panel), "preprocessing": screen.notes,
            "n_seeds_run": n_seeds, "hits": values, "strategies": [s.name for s in strategies],
            "wall_seconds": round(time.time() - t0, 1)}
    (out / "benchmark_norman2019.json").write_text(json.dumps(
        {"meta": meta, "summary": agg.to_dict("records"), "paired_differences": diffs.to_dict("records"),
         "calibration": calib.to_dict("records")}, indent=2, default=float))
    return {"agg": agg, "diffs": diffs, "calib": calib, "runs": runs}

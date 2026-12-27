"""Second benchmark: which gene to perturb next (Replogle 2022, K562 essential screen, ~2,000 single-gene knockdowns).

PROTOCOL_GENES is fixed before the reported run. Development used seeds >= 1000; reported results use seeds 0..29.

Objective A, hit finding: hit = perturbation in the top decile (primary) or top quartile of **noise-corrected effect
magnitude** over the whole pool, ``sqrt(max(||profile||^2 - noise floor, 0))`` on a 2,000-gene control-HVG panel, where
the noise floor is the expected squared norm of pseudobulk noise given the perturbation's cell count. Raw magnitude
``||profile||`` (the Norman convention) is reported as a sensitivity check because it is confounded with cell count.
Objective B, predicting the untested: after every round a fixed evaluator (``ProfileGP``) is trained on the revealed
perturbations and scored on (i) a random 20% of perturbations held out per seed and never proposable, and
(ii) the perturbations still untested. Error = sum of squared prediction errors / sum of squared truth, with the
expected noise floor subtracted from both ("fraction of true signal energy not explained"); 1.0 = predicting no effect.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from . import metrics as M
from .gene_campaign import GeneTrace, run_gene_campaign
from .gene_features import corrected_magnitude, public_from_screen
from .gene_strategies import default_gene_strategies, gene_variant_strategies
from .singles import SingleScreen

PROTOCOL_GENES = {
    "dataset": "Replogle 2022 K562 essential (scPerturb h5ad), perturbations with >= 20 cells",
    "n_seed_genes": 50,
    "batch_size": 50,
    "budget": 500,
    "test_fraction": 0.2,
    "n_seeds": 30,
    "panel": "2000 highly variable genes from control cells; own target entry zeroed",
    "model_target": "log1p(noise-corrected L2 magnitude)",
    "hit_definitions": {"corr_decile": "top 10% of noise-corrected magnitude (primary)",
                        "corr_quartile": "top 25% of noise-corrected magnitude",
                        "raw_decile": "top 10% of raw L2 magnitude (sensitivity)",
                        "raw_quartile": "top 25% of raw L2 magnitude (sensitivity)"},
    "primary_hits": "corr_decile",
    "primary_error": "test-set denoised relative error",
    "strategies_primary": ["random", "expr_high", "coexpr_neighbours", "kcenter", "gp_exploit", "gp_ucb", "gp_uncertainty"],
    "ucb_kappa": 1.0,
    "recall_levels": [0.5, 0.8],
    "budgets_checked": [100, 200, 300, 500],
    "ci": "95% t-interval over seeds",
}


def _budgets() -> list[int]:
    return list(PROTOCOL_GENES["budgets_checked"])


HIT_DEFS = list(PROTOCOL_GENES["hit_definitions"])

_SCREEN: SingleScreen | None = None


def _init(screen: SingleScreen) -> None:
    global _SCREEN
    _SCREEN = screen
    os.environ["OMP_NUM_THREADS"] = "1"


def _compress_calibration(tr: GeneTrace) -> None:
    """Replace per-gene calibration arrays by their per-round summaries (keeps worker results small)."""
    rows = []
    for rec in tr.profile_calib:
        for subset in ("test", "untested"):
            c = rec[subset]
            sd, sq = c["sd"], c["sq_err"] - c["floor"]
            rho = stats.spearmanr(sd, sq).statistic if np.ptp(sd) > 0 else float("nan")
            q = np.minimum((stats.rankdata(sd) - 1) * 5 // len(sd), 4).astype(int)
            rows.append({"experiments": rec["experiments"], "subset": subset, "spearman_sd_err": float(rho),
                         **{f"q{i}_err": float(np.mean(sq[q == i])) for i in range(5)},
                         **{f"q{i}_sd": float(np.mean(sd[q == i])) for i in range(5)}})
    tr.profile_calib = rows


def _one(args):
    strategy, seed, evaluate = args
    tr = run_gene_campaign(_SCREEN, strategy, seed, n_seed=PROTOCOL_GENES["n_seed_genes"], batch_size=PROTOCOL_GENES["batch_size"],
                           budget=PROTOCOL_GENES["budget"], test_fraction=PROTOCOL_GENES["test_fraction"], evaluate=evaluate)
    _compress_calibration(tr)
    return tr


def run_all_genes(screen: SingleScreen, strategies, seeds, *, workers: int | None = None, evaluate: bool = True) -> list[GeneTrace]:
    jobs = [(s, sd, evaluate) for s in strategies for sd in seeds]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        _init(screen)
        return [_one(j) for j in jobs]
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(screen,)) as ex:
        return list(ex.map(_one, jobs, chunksize=1))


def hit_flags(screen: SingleScreen) -> dict[str, np.ndarray]:
    pub = public_from_screen(screen)
    corr = corrected_magnitude(screen.profiles(), screen.n_cells, pub)
    raw = screen.magnitude()
    return {"corr_decile": corr >= np.quantile(corr, 0.9), "corr_quartile": corr >= np.quantile(corr, 0.75),
            "raw_decile": raw >= np.quantile(raw, 0.9), "raw_quartile": raw >= np.quantile(raw, 0.75)}


def _hit_curve(tr: GeneTrace, flags: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    x = np.asarray(tr.experiments)
    order = np.asarray(tr.order_global)
    found = np.array([flags[order[:n]].sum() for n in x])
    avail = int(flags[tr.pool_global].sum())
    return x, found, avail


def _auc(x: np.ndarray, frac: np.ndarray) -> float:
    return float(np.trapezoid(frac, x) / (x[-1] - x[0]))


def summarise_hits(traces: list[GeneTrace], flags: dict[str, np.ndarray]) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, curves = [], []
    budget = PROTOCOL_GENES["budget"]
    for tr in traces:
        for d, fl in flags.items():
            x, found, avail = _hit_curve(tr, fl)
            frac = found / avail
            row = {"strategy": tr.strategy, "seed": tr.seed, "hitdef": d, "n_hits_available": avail, "auc": _auc(x, frac),
                   "enrichment_at_budget": float(frac[-1] / (x[-1] / len(tr.pool_global)))}
            for b in _budgets():
                row[f"hits@{b}"] = float(frac[np.flatnonzero(x == b)[0]]) if b in x else np.nan
            for lvl in PROTOCOL_GENES["recall_levels"]:
                hit = np.flatnonzero(frac >= lvl - 1e-9)
                row[f"to{int(lvl * 100)}"] = float(x[hit[0]]) if len(hit) else float(budget)
                row[f"reach{int(lvl * 100)}"] = float(len(hit) > 0)
            rows.append(row)
            for xi, fi in zip(x, frac):
                curves.append({"strategy": tr.strategy, "seed": tr.seed, "hitdef": d, "experiments": int(xi), "hit_fraction": float(fi)})
            if tr.strategy == "random":      # clairvoyant reference with the same seed set
                h0 = found[0]
                of = np.minimum(avail, h0 + (x - x[0])) / avail
                o = {"strategy": "oracle", "seed": tr.seed, "hitdef": d, "n_hits_available": avail, "auc": _auc(x, of),
                     "enrichment_at_budget": float(of[-1] / (x[-1] / len(tr.pool_global)))}
                for b in _budgets():
                    o[f"hits@{b}"] = float(of[np.flatnonzero(x == b)[0]])
                for lvl in PROTOCOL_GENES["recall_levels"]:
                    hit = np.flatnonzero(of >= lvl - 1e-9)
                    o[f"to{int(lvl * 100)}"] = float(x[hit[0]]) if len(hit) else float(budget)
                    o[f"reach{int(lvl * 100)}"] = float(len(hit) > 0)
                rows.append(o)
                for xi, fi in zip(x, of):
                    curves.append({"strategy": "oracle", "seed": tr.seed, "hitdef": d, "experiments": int(xi), "hit_fraction": float(fi)})
    return pd.DataFrame(rows), pd.DataFrame(curves)


def summarise_error(traces: list[GeneTrace]) -> pd.DataFrame:
    rows = []
    for tr in traces:
        for ev in tr.model_eval:
            rows.append({"strategy": tr.strategy, "seed": tr.seed, **ev})
    return pd.DataFrame(rows)


def _hit_metrics() -> list[str]:
    return ["auc", "enrichment_at_budget", "to50", "to80", "reach50", "reach80"] + [f"hits@{b}" for b in _budgets()]


ERR_METRICS = ["test_rel_err_denoised", "untested_rel_err_denoised", "test_rel_err", "untested_rel_err", "test_mean_gene_corr",
               "test_rel_err_baseline_mean_denoised", "untested_rel_err_baseline_mean_denoised"]


def aggregate_hits(runs: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (d, s), g in runs.groupby(["hitdef", "strategy"], sort=False):
        row = {"hitdef": d, "strategy": s, "n_seeds": len(g)}
        for m in _hit_metrics():
            mean, lo, hi = M.mean_ci(g[m])
            row[m], row[f"{m}_lo"], row[f"{m}_hi"] = mean, lo, hi
        out.append(row)
    return pd.DataFrame(out)


def error_at(errors: pd.DataFrame) -> pd.DataFrame:
    """Per-seed error at fixed experiment counts plus the mean over the post-seed rounds."""
    rows = []
    for (s, sd), g in errors.groupby(["strategy", "seed"]):
        g = g.sort_values("experiments")
        row = {"strategy": s, "seed": sd}
        for m in ERR_METRICS:
            for b in _budgets():
                v = g.loc[g.experiments == b, m]
                row[f"{m}@{b}"] = float(v.iloc[0]) if len(v) else np.nan
            row[f"{m}_mean_rounds"] = float(g.loc[g.experiments > g.experiments.min(), m].mean())
        rows.append(row)
    return pd.DataFrame(rows)


def aggregate_errors(per_seed: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in per_seed.columns if c not in ("strategy", "seed")]
    out = []
    for s, g in per_seed.groupby("strategy", sort=False):
        row = {"strategy": s, "n_seeds": len(g)}
        for c in cols:
            mean, lo, hi = M.mean_ci(g[c].dropna())
            row[c], row[f"{c}_lo"], row[f"{c}_hi"] = mean, lo, hi
        out.append(row)
    return pd.DataFrame(out)


def paired(df: pd.DataFrame, metrics: dict[str, bool], pairs: list[tuple[str, str]], by: list[str]) -> pd.DataFrame:
    """Per-seed differences a - b with a 95% interval; ``metrics`` maps name -> higher_is_better."""
    out = []
    keys = df.groupby(by).size().index if by else [None]
    for key in keys:
        g = df if key is None else df[(df[by] == (key if isinstance(key, tuple) else (key,))).all(axis=1)]
        for a, b in pairs:
            for m, hib in metrics.items():
                pa, pb = g[g.strategy == a].set_index("seed")[m], g[g.strategy == b].set_index("seed")[m]
                d = (pa - pb).dropna()
                if not len(d):
                    continue
                mean, lo, hi = M.mean_ci(d)
                row = dict(zip(by, key if isinstance(key, tuple) else (key,))) if by else {}
                row.update({"a": a, "b": b, "metric": m, "diff": mean, "lo": lo, "hi": hi,
                            "a_better_frac": float(((d > 0) if hib else (d < 0)).mean()), "n": len(d)})
                out.append(row)
    return pd.DataFrame(out)


def calibration_a(traces: list[GeneTrace]) -> pd.DataFrame:
    rows = []
    by = {}
    for t in traces:
        if t.predictions:
            by.setdefault(t.strategy, []).append(t)
    for s, ts in by.items():
        for label, kw in [("all_untested", {}), ("picked_batches", {"picked_only": True})]:
            per = [M.calibration_summary(t.predictions, **kw) for t in ts]
            per = [p for p in per if p]
            row = {"strategy": s, "subset": label}
            for k in per[0]:
                vals = [p[k] for p in per if np.isfinite(p[k])]
                row[k] = float(np.mean(vals))
                if k != "n" and len(vals) > 1:
                    row[k + "_ci"] = M.mean_ci(vals)[2] - row[k]
            rows.append(row)
    rel = []
    for s, ts in by.items():
        for r in M.reliability_table([p for t in ts for p in t.predictions]):
            rel.append({"strategy": s, **r})
    return pd.DataFrame(rows), pd.DataFrame(rel)


def calibration_b(traces: list[GeneTrace]) -> pd.DataFrame:
    rows = []
    for tr in traces:
        for r in tr.profile_calib:
            rows.append({"strategy": tr.strategy, "seed": tr.seed, **r})
    df = pd.DataFrame(rows)
    return df.groupby(["strategy", "subset"], sort=False).mean(numeric_only=True).reset_index().drop(columns=["seed"])


def run_benchmark_genes(screen: SingleScreen, out_dir: str | Path, *, n_seeds: int | None = None, workers: int | None = None,
                        include_variants: bool = True) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    seeds = list(range(n_seeds or PROTOCOL_GENES["n_seeds"]))
    t0 = time.time()
    traces = run_all_genes(screen, default_gene_strategies(), seeds, workers=workers, evaluate=True)
    if include_variants:
        traces += run_all_genes(screen, gene_variant_strategies(), seeds, workers=workers, evaluate=False)
    flags = hit_flags(screen)
    runs, curves = summarise_hits(traces, flags)
    agg = aggregate_hits(runs)
    errors = summarise_error(traces)
    per_seed_err = error_at(errors)
    agg_err = aggregate_errors(per_seed_err)
    hit_pairs = [("gp_ucb", "random"), ("gp_ucb", "expr_high"), ("gp_ucb", "coexpr_neighbours"), ("gp_ucb", "gp_exploit"),
                 ("gp_exploit", "random"), ("gp_exploit", "expr_high"), ("expr_high", "random"), ("coexpr_neighbours", "random"),
                 ("gp_ucb", "oracle")]
    hb = _budgets()
    hit_metrics = {"auc": True, "to50": False, "to80": False, f"hits@{hb[1]}": True, f"hits@{hb[-1]}": True}
    diffs_hits = paired(runs, hit_metrics, hit_pairs, ["hitdef"])
    err_pairs = [("gp_uncertainty", "random"), ("gp_ucb", "random"), ("gp_exploit", "random"), ("kcenter", "random"),
                 ("expr_high", "random"), ("coexpr_neighbours", "random"), ("gp_uncertainty", "kcenter"),
                 ("gp_uncertainty", "gp_ucb"), ("gp_ucb", "gp_exploit")]
    err_metrics = {m: False for m in [f"test_rel_err_denoised@{hb[-1]}", "test_rel_err_denoised_mean_rounds",
                                      f"untested_rel_err_denoised@{hb[-1]}", "untested_rel_err_denoised_mean_rounds"]}
    diffs_err = paired(per_seed_err, err_metrics, err_pairs, [])
    calib_a, rel_a = calibration_a(traces)
    calib_b = calibration_b([t for t in traces if t.profile_calib])
    curve_mean = curves.groupby(["hitdef", "strategy", "experiments"]).hit_fraction.agg(["mean", "std", "count"]).reset_index()
    err_curve = errors.groupby(["strategy", "experiments"])[ERR_METRICS].agg(["mean", "std", "count"])
    err_curve.columns = ["_".join(c) for c in err_curve.columns]
    err_curve = err_curve.reset_index()
    runs.to_csv(out / "genes_hit_runs.csv", index=False)
    agg.to_csv(out / "genes_hit_summary.csv", index=False)
    diffs_hits.to_csv(out / "genes_hit_paired_differences.csv", index=False)
    curve_mean.to_csv(out / "genes_hit_curves.csv", index=False)
    per_seed_err.to_csv(out / "genes_error_runs.csv", index=False)
    agg_err.to_csv(out / "genes_error_summary.csv", index=False)
    diffs_err.to_csv(out / "genes_error_paired_differences.csv", index=False)
    err_curve.to_csv(out / "genes_error_curves.csv", index=False)
    calib_a.to_csv(out / "genes_calibration_hits.csv", index=False)
    rel_a.to_csv(out / "genes_calibration_hits_reliability.csv", index=False)
    calib_b.to_csv(out / "genes_calibration_profile.csv", index=False)
    plot_genes(agg, curves, errors, rel_a, calib_a, calib_b, out / "benchmark_replogle2022.png")
    diag = screen_diagnostics(screen)
    meta = {"protocol": PROTOCOL_GENES, "diagnostics": diag, "n_perts": screen.n_perts, "preprocessing": screen.notes,
            "n_seeds_run": len(seeds), "wall_seconds": round(time.time() - t0, 1)}
    (out / "benchmark_replogle2022.json").write_text(json.dumps(
        {"meta": meta, "hit_summary": agg.to_dict("records"), "hit_paired_differences": diffs_hits.to_dict("records"),
         "error_summary": agg_err.to_dict("records"), "error_paired_differences": diffs_err.to_dict("records"),
         "calibration_hits": calib_a.to_dict("records"), "calibration_profile": calib_b.to_dict("records")},
        indent=2, default=float))
    return {"agg": agg, "agg_err": agg_err, "diffs_hits": diffs_hits, "diffs_err": diffs_err, "calib_a": calib_a, "calib_b": calib_b,
            "diag": diag}


def screen_diagnostics(screen: SingleScreen) -> dict:
    """Is effect magnitude confounded with cell count or knockdown strength? (evaluation-side)"""
    pub = public_from_screen(screen)
    raw = screen.magnitude()
    corr = corrected_magnitude(screen.profiles(), screen.n_cells, pub)
    floor = pub.floor_var_sum * (1.0 / screen.n_cells + 1.0 / pub.n_ctrl)
    ok = ~np.isnan(screen.knockdown)
    ti = screen.target_idx
    ok2 = ti >= 0
    sp = lambda a, b: float(stats.spearmanr(a, b).statistic)  # noqa: E731
    # partial correlation of raw magnitude with log cells given knockdown, via ranks
    def resid(y, x):
        ry, rx = stats.rankdata(y), stats.rankdata(x)
        return ry - np.polyval(np.polyfit(rx, ry, 1), rx)
    return {
        "n_perturbations": int(screen.n_perts),
        "n_cells_median": float(np.median(screen.n_cells)), "n_cells_min": int(screen.n_cells.min()),
        "n_cells_max": int(screen.n_cells.max()),
        "noise_floor_share_of_raw_sq_median": float(np.median(floor / raw ** 2)),
        "spearman_raw_magnitude_vs_n_cells": sp(raw, screen.n_cells),
        "spearman_corrected_magnitude_vs_n_cells": sp(corr, screen.n_cells),
        "spearman_raw_vs_corrected": sp(raw, corr),
        "spearman_corrected_vs_knockdown": sp(corr[ok], screen.knockdown[ok]),
        "spearman_raw_vs_knockdown": sp(raw[ok], screen.knockdown[ok]),
        "spearman_knockdown_vs_n_cells": sp(screen.knockdown[ok], screen.n_cells[ok]),
        "spearman_corrected_vs_target_ctrl_mean": sp(corr[ok2], screen.ctrl_mean[ti[ok2]]),
        "n_targets_without_expression": int((~ok2).sum()),
        "hit_overlap_corr_vs_raw_decile": float((hit_flags(screen)["corr_decile"] & hit_flags(screen)["raw_decile"]).sum()
                                                 / hit_flags(screen)["corr_decile"].sum()),
        "median_n_cells_hits_corr_decile": float(np.median(screen.n_cells[hit_flags(screen)["corr_decile"]])),
        "median_n_cells_nonhits": float(np.median(screen.n_cells[~hit_flags(screen)["corr_decile"]])),
    }


COLORS = {"random": "#7f7f7f", "expr_high": "#d95f02", "coexpr_neighbours": "#a6761d", "kcenter": "#66a61e",
          "gp_exploit": "#1b9e77", "gp_ucb": "#7570b3", "gp_uncertainty": "#1f78b4", "oracle": "#000000"}
LABELS = {"random": "1 Random", "expr_high": "2a Control expression", "coexpr_neighbours": "2b Co-expression neighbours of hits",
          "kcenter": "2c Diversity (k-center)", "gp_exploit": "3 GP exploit", "gp_ucb": "4 GP + UCB",
          "gp_uncertainty": "5 GP pure uncertainty", "oracle": "Oracle (reference)"}


def plot_genes(agg, curves, errors, rel_a, calib_a, calib_b, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 3, figsize=(17, 9.5))
    show = ["random", "expr_high", "coexpr_neighbours", "kcenter", "gp_exploit", "gp_ucb", "gp_uncertainty", "oracle"]
    for a, d, title in [(ax[0, 0], "corr_decile", "A1. Hits: top 10% noise-corrected effect (primary)"),
                        (ax[0, 1], "raw_decile", "A2. Sensitivity: top 10% raw effect magnitude")]:
        c = curves[curves.hitdef == d]
        for s in show:
            g = c[c.strategy == s].groupby("experiments").hit_fraction
            m, half = g.mean(), 1.96 * g.std() / np.sqrt(g.count())
            a.plot(m.index, m.values, color=COLORS[s], label=LABELS[s], lw=2.2 if s == "gp_ucb" else 1.4, ls="--" if s == "oracle" else "-")
            if s != "oracle":
                a.fill_between(m.index, (m - half).values, (m + half).values, color=COLORS[s], alpha=0.15, lw=0)
        a.set_xlabel("experiments run (including 50 seed genes)"); a.set_ylabel("fraction of available hits found")
        a.set_title(title, loc="left", fontsize=10); a.grid(alpha=0.25)

    a = ax[0, 2]
    defs = ["corr_decile", "corr_quartile", "raw_decile"]
    strat = ["random", "expr_high", "coexpr_neighbours", "kcenter", "gp_exploit", "gp_ucb", "gp_uncertainty"]
    for j, d in enumerate(defs):
        for i, s in enumerate(strat):
            r = agg[(agg.hitdef == d) & (agg.strategy == s)].iloc[0]
            y = j * (len(strat) + 1) + (len(strat) - 1 - i)
            a.errorbar(r.auc, y, xerr=[[r.auc - r.auc_lo], [r.auc_hi - r.auc]], fmt="o", color=COLORS[s], capsize=2, ms=4)
        a.text(1.0, j * (len(strat) + 1) + len(strat) - 0.3, {"corr_decile": "top 10%, corrected", "corr_quartile": "top 25%, corrected",
                                                           "raw_decile": "top 10%, raw"}[d], transform=a.get_yaxis_transform(), ha="right", fontsize=8, weight="bold")
    a.set_yticks([j * (len(strat) + 1) + (len(strat) - 1 - i) for j in range(len(defs)) for i in range(len(strat))])
    a.set_yticklabels([LABELS[s] for _ in defs for s in strat], fontsize=6.5)
    a.set_xlabel("area under hit curve (mean, 95% interval)"); a.set_title("A3. AUC by strategy and hit definition", loc="left", fontsize=10)
    a.grid(alpha=0.25, axis="x")

    for a, key, title in [(ax[1, 0], "test", "B1. Error on held-out test genes (primary)"),
                          (ax[1, 1], "untested", "B2. Error on genes still untested (selection-confounded)")]:
        for s in strat:
            g = errors[errors.strategy == s].groupby("experiments")[f"{key}_rel_err_denoised"]
            m, half = g.mean(), 1.96 * g.std() / np.sqrt(g.count())
            a.plot(m.index, m.values, color=COLORS[s], label=LABELS[s], lw=2.2 if s in ("gp_ucb", "gp_uncertainty") else 1.4)
            a.fill_between(m.index, (m - half).values, (m + half).values, color=COLORS[s], alpha=0.15, lw=0)
        base = errors[errors.strategy == "random"].groupby("experiments")[f"{key}_rel_err_baseline_mean_denoised"].mean()
        a.plot(base.index, base.values, color="k", ls=":", lw=1, label="no model: mean profile of tested genes (random)")
        a.set_xlabel("experiments run"); a.set_ylabel("unexplained signal energy (denoised; 1 = predict no effect)")
        a.set_title(title, loc="left", fontsize=10); a.grid(alpha=0.25)

    a = ax[1, 2]
    r = rel_a[rel_a.strategy == "gp_ucb"]
    if len(r):
        lim = max(r.pred_sd.max(), r.rms_error.max()) * 1.2
        a.plot([0, lim], [0, lim], "k:", lw=1, label="calibrated (hits model)")
        a.plot(r.pred_sd, r.rms_error, "o-", color=COLORS["gp_ucb"], label="GP+UCB: log-magnitude, untested genes")
        a.set_xlim(0, lim); a.set_ylim(0, lim)
        cs = calib_a[(calib_a.strategy == "gp_ucb") & (calib_a.subset == "all_untested")]
        txt = ""
        if len(cs):
            cs = cs.iloc[0]
            txt = f"68% interval covers {cs.coverage68:.0%}, 95% covers {cs.coverage95:.0%}\nrank corr(sd, |error|) = {cs.spearman_sd_abs_err:.2f}"
        cb = calib_b[(calib_b.strategy == "gp_uncertainty") & (calib_b.subset == "test")]
        if len(cb):
            txt += f"\nprofile GP sd vs sq. error (test genes): rank corr {cb.iloc[0].spearman_sd_err:.2f}"
        a.text(0.03, 0.97, txt, transform=a.transAxes, va="top", fontsize=8)
        a.legend(loc="lower right", fontsize=8, frameon=False)
    a.set_xlabel("predicted sd (quintile bins)"); a.set_ylabel("RMS actual error")
    a.set_title("C. Calibration of the uncertainty", loc="left", fontsize=10); a.grid(alpha=0.25)
    h, l = ax[0, 0].get_legend_handles_labels()
    h2, l2 = ax[1, 0].get_legend_handles_labels()
    keep = [(x, y) for x, y in zip(h2, l2) if y.startswith("no model")]
    fig.legend(h + [k[0] for k in keep], l + [k[1] for k in keep], loc="lower center", ncol=5, fontsize=8.5, frameon=False)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(path, dpi=120)
    plt.close(fig)

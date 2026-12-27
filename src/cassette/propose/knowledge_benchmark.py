"""Third benchmark: does public prior knowledge help the gene proposer on Replogle 2022 (K562 essential)?

Same protocol as :mod:`gene_benchmark` (pool, held-out split, seed 50, batch 50, budget 500, 30 seeds, both objectives,
noise-corrected magnitude, same metrics) so the tables sit next to the existing ones. ``PROTOCOL_KNOWLEDGE`` below is fixed
before the reported run; development used seeds 1000-1005 only.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import gene_benchmark as GB
from .gene_campaign import GeneTrace, run_gene_campaign
from .gene_strategies import ExprHigh, GeneRandom, GPMagnitude, KCenter
from .knowledge import KnowledgeBase
from .knowledge_strategies import (
    CLEAN_SOURCES, DEPMAP_ALL_SOURCES, knowledge_ablations, knowledge_models, knowledge_objective_b, knowledge_rules,
)
from .singles import SingleScreen

PROTOCOL_KNOWLEDGE = {
    "inherits": "PROTOCOL_GENES (gene_benchmark.py): pool, 20% held-out split, 50 seed genes, batch 50, budget 500, 30 seeds, "
                "noise-corrected magnitude, top-decile primary hits, same evaluators and metrics",
    "dev_seeds": [1000, 1001, 1002, 1003, 1004, 1005],
    "report_seeds": list(range(30)),
    "knowledge_sources": ["go", "complex", "string", "reactome", "depmap", "genept"],
    "headline_depmap": "all myeloid lines (including K562) removed",
    "knowledge_only_rules": ["h_depmap_nomyeloid", "h_depmap_nok562", "h_depmap_all", "h_depmap_k562_only", "h_complex", "h_string",
                             "h_composite", "h_composite_expr"],
    "headline_models": ["gpk_exploit", "gpk_ucb"],
    "ablation_models": [s.name for s in knowledge_ablations()],
    "objective_b": ["gpk_uncertainty", "kb_kcenter"],
    "rerun_for_reference": ["random", "expr_high", "kcenter", "gp_uncertainty"],
    "evaluators": {"": "original evaluator: control + revealed-profile features",
                   "k_": "same evaluator plus all knowledge blocks (clean DepMap)",
                   "kall_": "same evaluator plus all knowledge blocks with DepMap all lines (random only)"},
    "best_rule_selected_on": "dev seeds (AUC, primary hits); the choice is fixed in the report before the reported run",
    "ci": "95% t-interval over seeds",
}

_SCREEN: SingleScreen | None = None
_KB: KnowledgeBase | None = None


def _init(screen: SingleScreen, kb: KnowledgeBase) -> None:
    global _SCREEN, _KB
    _SCREEN, _KB = screen, kb
    os.environ["OMP_NUM_THREADS"] = "1"


def evaluators_for(strategy_name: str) -> dict:
    """New strategies are scored by the original evaluator ("") and the knowledge evaluator ("k_"). Re-run existing
    strategies already have the original score in the committed results, so only the knowledge evaluator is computed;
    ``random`` also gets the all-cell-lines DepMap variant ("kall_")."""
    ev = {"k_": tuple(CLEAN_SOURCES)}
    if strategy_name not in REFERENCE_EVAL:
        ev = {"": None, **ev}
    if strategy_name == "random":
        ev["kall_"] = tuple(DEPMAP_ALL_SOURCES)
    return ev


def _one(args) -> GeneTrace:
    strategy, seed, evaluate = args
    P = GB.PROTOCOL_GENES
    tr = run_gene_campaign(_SCREEN, strategy, seed, n_seed=P["n_seed_genes"], batch_size=P["batch_size"], budget=P["budget"],
                           test_fraction=P["test_fraction"], evaluate=evaluate, kb=_KB, evaluators=evaluators_for(strategy.name))
    _compress_calibration(tr)
    return tr


def _compress_calibration(tr: GeneTrace) -> None:
    from scipy import stats

    rows = []
    for rec in tr.profile_calib:
        for key, c in rec.items():
            if key == "experiments":
                continue
            sd, sq = c["sd"], c["sq_err"] - c["floor"]
            rho = stats.spearmanr(sd, sq).statistic if np.ptp(sd) > 0 else float("nan")
            q = np.minimum((stats.rankdata(sd) - 1) * 5 // len(sd), 4).astype(int)
            prefix, subset = (key.rsplit("_", 1)[0] + "_", key.rsplit("_", 1)[1]) if "_" in key else ("", key)
            rows.append({"experiments": rec["experiments"], "evaluator": prefix, "subset": subset, "spearman_sd_err": float(rho),
                         **{f"q{i}_err": float(np.mean(sq[q == i])) for i in range(5)},
                         **{f"q{i}_sd": float(np.mean(sd[q == i])) for i in range(5)}})
    tr.profile_calib = rows


def run_jobs(screen: SingleScreen, kb: KnowledgeBase, jobs: list, workers: int | None = None) -> list[GeneTrace]:
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        _init(screen, kb)
        return [_one(j) for j in jobs]
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(screen, kb)) as ex:
        return list(ex.map(_one, jobs, chunksize=1))


def reference_strategies() -> list:
    """Existing knowledge-free strategies re-run only to score them with the knowledge evaluator (and to check reproducibility)."""
    from .gene_strategies import GPUncertainty

    return [GeneRandom(), ExprHigh(), KCenter(), GPUncertainty()]


def hit_runs(traces: list[GeneTrace], screen: SingleScreen) -> tuple[pd.DataFrame, pd.DataFrame]:
    return GB.summarise_hits(traces, GB.hit_flags(screen))


def dev_summary(runs: pd.DataFrame, hitdef: str = "corr_decile") -> pd.DataFrame:
    g = runs[(runs.hitdef == hitdef)].groupby("strategy")
    cols = ["auc", "enrichment_at_budget", "hits@100", "hits@200", "hits@500"]
    return g[cols].mean().sort_values("auc", ascending=False)


# ======================================================================================================
# The reported run
# ======================================================================================================
BUDGETS = [100, 200, 500]
BEST_RULE = "h_composite"            # best knowledge-only rule on the dev seeds (AUC, primary hits); fixed before the reported run
PREVIOUS_BEST_MODEL = "gp_exploit"   # best knowledge-free model of the existing benchmark by AUC (gp_ucb is reported as well)
NEW_NO_EVAL = ["h_depmap_nok562", "h_depmap_all", "h_depmap_k562_only", "h_complex", "h_string", "h_composite_expr", "gpk_ucb",
               "gpk_exploit_depmap_all", "gpk_noresp", "gpk_only"] + [f"gpk_{w}_{s}" for w in ("with", "without") for s in CLEAN_SOURCES]
NEW_EVAL = ["h_depmap_nomyeloid", "h_composite", "gpk_exploit", "gpk_uncertainty", "kb_kcenter", "gpk_ucb"]
REFERENCE_EVAL = ["random", "expr_high", "kcenter", "gp_uncertainty"]       # re-run to score them with the knowledge evaluator


def _all_new_strategies() -> dict:
    s = {x.name: x for x in knowledge_rules() + knowledge_models() + knowledge_ablations() + knowledge_objective_b()}
    return s


def build_jobs(seeds) -> list:
    new = _all_new_strategies()
    ref = {s.name: s for s in reference_strategies()}
    jobs = []
    for name in list(new):
        for sd in seeds:
            jobs.append((new[name], sd, name in NEW_EVAL))
    for name in REFERENCE_EVAL:
        for sd in seeds:
            jobs.append((ref[name], sd, True))
    return jobs


def enrichment_columns(runs: pd.DataFrame, n_pool: int) -> pd.DataFrame:
    runs = runs.copy()
    for b in BUDGETS:
        runs[f"enrich@{b}"] = runs[f"hits@{b}"] * n_pool / b
    return runs


def _gap_closed(runs: pd.DataFrame, hitdef: str) -> pd.DataFrame:
    """Per seed: share of the random-to-oracle gap closed, in AUC and in enrichment at each budget."""
    g = runs[runs.hitdef == hitdef]
    out = []
    metrics = ["auc"] + [f"enrich@{b}" for b in BUDGETS]
    rnd = g[g.strategy == "random"].set_index("seed")
    orc = g[g.strategy == "oracle"].set_index("seed")
    for s, gs in g.groupby("strategy"):
        if s in ("random", "oracle"):
            continue
        gs = gs.set_index("seed")
        row = {"strategy": s, "hitdef": hitdef}
        for m in metrics:
            frac = ((gs[m] - rnd[m]) / (orc[m] - rnd[m])).dropna()
            mean, lo, hi = M_mean_ci(frac)
            row[f"gap_closed_{m}"], row[f"gap_closed_{m}_lo"], row[f"gap_closed_{m}_hi"] = mean, lo, hi
        out.append(row)
    return pd.DataFrame(out)


def M_mean_ci(v):
    from . import metrics as M

    return M.mean_ci(v)


def _err_runs(traces: list[GeneTrace], prefix: str) -> pd.DataFrame:
    rows = []
    for tr in traces:
        for ev in tr.model_eval:
            if f"{prefix}test_rel_err_denoised" not in ev:
                continue
            rows.append({"strategy": tr.strategy, "seed": tr.seed, "experiments": ev["experiments"],
                         **{m: ev[f"{prefix}{m}"] for m in GB.ERR_METRICS if f"{prefix}{m}" in ev}})
    return pd.DataFrame(rows)


def run_benchmark_knowledge(screen: SingleScreen, kb: KnowledgeBase, out_dir: str | Path, old_dir: str | Path, *,
                            n_seeds: int | None = None, workers: int | None = None, traces_cache: str | Path | None = None) -> dict:
    """Run every strategy on every seed and write the tables. ``traces_cache`` (a pickle path) stores the raw campaigns right
    after they finish, so a failure while tabulating does not cost the run; if the file exists it is loaded instead."""
    from . import metrics as M

    out, old = Path(out_dir), Path(old_dir)
    out.mkdir(parents=True, exist_ok=True)
    seeds = list(range(n_seeds or len(PROTOCOL_KNOWLEDGE["report_seeds"])))
    t0 = time.time()
    import pickle

    traces = None
    if traces_cache and Path(traces_cache).exists():
        traces = pickle.loads(Path(traces_cache).read_bytes())
        if sorted({t.seed for t in traces}) != seeds or len(traces) != len(build_jobs(seeds)):
            print(f"ignoring {traces_cache}: it was written for different seeds or strategies than requested ({len(seeds)} seeds)")
            traces = None
    if traces is None:
        traces = run_jobs(screen, kb, build_jobs(seeds), workers=workers)
        if traces_cache:
            Path(traces_cache).parent.mkdir(parents=True, exist_ok=True)
            Path(traces_cache).write_bytes(pickle.dumps(traces))
    flags = GB.hit_flags(screen)
    runs, curves = GB.summarise_hits(traces, flags)
    n_pool = len(traces[0].pool_global)

    # ---- reproducibility of the existing results: strategies re-run here must equal the committed run
    old_runs = pd.read_csv(old / "genes_hit_runs.csv")
    keys = ["strategy", "seed", "hitdef"]
    cols = ["auc", "enrichment_at_budget"] + [f"hits@{b}" for b in GB._budgets()]
    rep = runs[runs.strategy.isin(REFERENCE_EVAL)].merge(old_runs, on=keys, suffixes=("_new", "_old"))
    repro = pd.DataFrame([{"strategy": s, "n": len(g), **{f"max_abs_diff_{c}": float((g[f"{c}_new"] - g[f"{c}_old"]).abs().max()) for c in cols}}
                          for s, g in rep.groupby("strategy")])
    # merged table: previous strategies come from the committed run (same seeds, same splits); new ones from this run
    merged = pd.concat([old_runs[~old_runs.strategy.isin(runs.strategy.unique()) | (old_runs.strategy == "oracle")],
                        runs[runs.strategy != "oracle"]], ignore_index=True)
    merged = enrichment_columns(merged, n_pool)
    agg_cols = ["auc", "enrichment_at_budget"] + [f"hits@{b}" for b in BUDGETS] + [f"enrich@{b}" for b in BUDGETS]
    rows = []
    for (hd, s), g in merged.groupby(["hitdef", "strategy"], sort=False):
        row = {"hitdef": hd, "strategy": s, "n_seeds": len(g), "source": "this run" if s in set(runs.strategy) else "committed run"}
        for m in agg_cols:
            mean, lo, hi = M.mean_ci(g[m])
            row[m], row[f"{m}_lo"], row[f"{m}_hi"] = mean, lo, hi
        rows.append(row)
    table = pd.DataFrame(rows)

    # ---- paired differences (per-seed, same seed set and split for every strategy)
    pair_list = []
    for a in ("gpk_ucb", "gpk_exploit"):
        for b in (BEST_RULE, "h_depmap_nomyeloid", "h_depmap_all", "h_complex", "h_string", "h_composite_expr", PREVIOUS_BEST_MODEL, "gp_ucb",
                  "expr_high", "random"):
            pair_list.append((a, b))
    pair_list += [("gpk_ucb", "gpk_exploit"), ("gpk_exploit", "gpk_noresp"), ("gpk_exploit", "gpk_only"), ("gpk_noresp", BEST_RULE),
                  ("gpk_only", BEST_RULE), ("gpk_noresp", "gp_exploit_ctrl_only"), ("gpk_only", PREVIOUS_BEST_MODEL),
                  ("gpk_exploit_depmap_all", "gpk_exploit"), ("h_depmap_all", "h_depmap_nomyeloid"), ("h_depmap_k562_only", "h_depmap_nomyeloid"),
                  (BEST_RULE, "expr_high"), (BEST_RULE, "random"), ("h_composite_expr", BEST_RULE), ("gpk_exploit", "oracle"), ("gpk_ucb", "oracle")]
    pair_list += [(f"gpk_with_{s}", PREVIOUS_BEST_MODEL) for s in CLEAN_SOURCES]
    pair_list += [(f"gpk_without_{s}", "gpk_exploit") for s in CLEAN_SOURCES]
    metrics = {"auc": True, **{f"hits@{b}": True for b in BUDGETS}, f"enrich@{BUDGETS[-1]}": True}
    paired = GB.paired(merged, metrics, pair_list, ["hitdef"])
    gap = pd.concat([_gap_closed(merged, hd) for hd in GB.HIT_DEFS], ignore_index=True)

    # ---- objective B (predicting untested genes)
    err_frames, err_summ, err_pair = [], [], []
    for prefix in ("k_", "kall_"):
        e = _err_runs(traces, prefix)
        if not len(e):
            continue
        per = GB.error_at(e)
        per["evaluator"] = prefix
        err_frames.append(per)
    e0 = _err_runs(traces, "")
    base = GB.error_at(e0) if len(e0) else pd.DataFrame({"strategy": [], "seed": []})
    base["evaluator"] = ""
    old_err = pd.read_csv(old / "genes_error_runs.csv")
    old_err["evaluator"] = ""
    base_all = pd.concat([old_err[~old_err.strategy.isin(base.strategy.unique())], base], ignore_index=True)
    per_seed_err = pd.concat(err_frames + [base_all], ignore_index=True)
    hb = GB._budgets()
    for ev, g in per_seed_err.groupby("evaluator"):
        a = GB.aggregate_errors(g.drop(columns="evaluator"))
        a.insert(0, "evaluator", ev)
        err_summ.append(a)
        pairs_b = [(s, "random") for s in sorted(set(g.strategy)) if s != "random"]
        em = {m: False for m in [f"test_rel_err_denoised@{hb[-1]}", "test_rel_err_denoised_mean_rounds", f"untested_rel_err_denoised@{hb[-1]}"]}
        pd_ = GB.paired(g, em, pairs_b, [])
        pd_.insert(0, "evaluator", ev)
        err_pair.append(pd_)
        extra = [("gpk_uncertainty", "kb_kcenter"), ("gpk_uncertainty", "gpk_exploit"), ("gpk_exploit", "h_composite"),
                 ("gpk_uncertainty", "gp_uncertainty")]
        extra = [(a_, b_) for a_, b_ in extra if a_ in set(g.strategy) and b_ in set(g.strategy)]
        if extra:
            x = GB.paired(g, em, extra, [])
            x.insert(0, "evaluator", ev)
            err_pair.append(x)
    err_summary = pd.concat(err_summ, ignore_index=True)
    err_paired = pd.concat(err_pair, ignore_index=True)
    err_curves = []
    for prefix in ("", "k_", "kall_"):
        e = _err_runs(traces, prefix)
        if len(e):
            c = e.groupby(["strategy", "experiments"])[["test_rel_err_denoised", "untested_rel_err_denoised", "test_rel_err_baseline_mean_denoised"]].agg(["mean", "std", "count"])
            c.columns = ["_".join(x) for x in c.columns]
            c = c.reset_index()
            c.insert(0, "evaluator", prefix)
            err_curves.append(c)
    err_curves = pd.concat(err_curves, ignore_index=True)

    # ---- calibration
    calib_a, rel_a = GB.calibration_a([t for t in traces if t.strategy in ("gpk_exploit", "gpk_ucb")])
    prof = []
    for tr in traces:
        for r in tr.profile_calib:
            prof.append({"strategy": tr.strategy, "seed": tr.seed, **r})
    calib_b = (pd.DataFrame(prof).groupby(["strategy", "evaluator", "subset"], sort=False).mean(numeric_only=True).reset_index().drop(columns=["seed"])
               if prof else pd.DataFrame())

    # ---- curves for the plot (merge committed means with this run)
    cm = curves.groupby(["hitdef", "strategy", "experiments"]).hit_fraction.agg(["mean", "std", "count"]).reset_index()
    old_curves = pd.read_csv(old / "genes_hit_curves.csv")
    curve_all = pd.concat([old_curves[~old_curves.strategy.isin(set(cm.strategy)) | (old_curves.strategy == "oracle")],
                           cm[cm.strategy != "oracle"]], ignore_index=True)

    diag = knowledge_diagnostics(screen, kb)
    for name, df in [("know_hit_runs", merged), ("know_hit_table", table), ("know_hit_paired", paired), ("know_gap_closed", gap),
                     ("know_reproducibility", repro), ("know_error_runs", per_seed_err), ("know_error_summary", err_summary),
                     ("know_error_paired", err_paired), ("know_error_curves", err_curves), ("know_calibration_hits", calib_a),
                     ("know_calibration_hits_reliability", rel_a), ("know_calibration_profile", calib_b), ("know_hit_curves", curve_all)]:
        df.to_csv(out / f"{name}.csv", index=False)
    plot_knowledge(table, curve_all, err_curves, rel_a, calib_a, out / "benchmark_knowledge.png")
    meta = {"protocol": PROTOCOL_KNOWLEDGE, "protocol_genes": GB.PROTOCOL_GENES, "best_rule": BEST_RULE, "previous_best_model": PREVIOUS_BEST_MODEL,
            "n_seeds_run": len(seeds), "n_pool": n_pool, "wall_seconds": round(time.time() - t0, 1), "diagnostics": diag,
            "audit": kb.meta.get("audit", {})}
    (out / "benchmark_knowledge.json").write_text(json.dumps({"meta": meta, "hit_table": table.to_dict("records"),
                                                               "hit_paired": paired.to_dict("records"), "gap_closed": gap.to_dict("records"),
                                                               "error_summary": err_summary.to_dict("records"),
                                                               "error_paired": err_paired.to_dict("records"),
                                                               "reproducibility": repro.to_dict("records")}, indent=2, default=float))
    return {"table": table, "paired": paired, "gap": gap, "err_summary": err_summary, "err_paired": err_paired, "repro": repro, "diag": diag,
            "calib_a": calib_a, "calib_b": calib_b}


def knowledge_diagnostics(screen: SingleScreen, kb: KnowledgeBase) -> dict:
    """Evaluation-side: how much of the screen each source covers and how it relates to the answer (never fed to a strategy)."""
    from scipy import stats

    from .gene_features import corrected_magnitude, public_from_screen

    val = corrected_magnitude(screen.profiles(), screen.n_cells, public_from_screen(screen))
    out = {"coverage_of_perturbations": {}, "spearman_with_corrected_magnitude": {}, "n_perturbations": screen.n_perts}
    rows = kb.rows(screen.perts)
    out["found_in_any_source"] = float((rows >= 0).mean())
    for src, col in kb.meta.get("has", {}).items():
        out["coverage_of_perturbations"][src] = float(np.nanmean(kb.scalar(col, screen.perts) > 0))
    for key in kb.scalars:
        if key.startswith("has_"):
            continue
        x = kb.scalar(key, screen.perts)
        ok = ~np.isnan(x)
        out["spearman_with_corrected_magnitude"][key] = {"n": int(ok.sum()), "rho": float(stats.spearmanr(x[ok], val[ok]).statistic)}
    for src in kb.blocks:
        F = kb.features(screen.perts, [src])
        out["spearman_with_corrected_magnitude"][f"block:{src}"] = {
            c: float(stats.spearmanr(F[:, j], val).statistic) for j, c in enumerate(kb.block_cols[src])}
    return out


NAMES = {"random": "random", "expr_high": "control expression", "gp_exploit": "GP exploit (no knowledge)", "gp_ucb": "GP+UCB (no knowledge)",
         "h_depmap_nomyeloid": "rule: DepMap essential (no myeloid)", "h_depmap_all": "rule: DepMap essential (all lines)",
         "h_composite": "rule: composite", "h_complex": "rule: large complexes", "h_string": "rule: STRING degree",
         "gpk_exploit": "GP exploit + knowledge", "gpk_ucb": "GP+UCB + knowledge", "oracle": "oracle"}
COLS = {"random": "#7f7f7f", "expr_high": "#d95f02", "gp_exploit": "#1b9e77", "gp_ucb": "#66a61e", "h_depmap_nomyeloid": "#a6761d",
        "h_composite": "#e6ab02", "gpk_exploit": "#7570b3", "gpk_ucb": "#e7298a", "oracle": "#000000", "h_depmap_all": "#8c6d31"}


def plot_knowledge(table, curves, err_curves, rel_a, calib_a, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 3, figsize=(17, 9.5))
    a = ax[0, 0]
    c = curves[curves.hitdef == "corr_decile"]
    for s in ["random", "expr_high", "gp_exploit", "h_depmap_nomyeloid", "h_composite", "gpk_exploit", "gpk_ucb", "oracle"]:
        g = c[c.strategy == s].sort_values("experiments")
        if not len(g):
            continue
        m, half = g["mean"].to_numpy(), 1.96 * g["std"].to_numpy() / np.sqrt(g["count"].to_numpy())
        a.plot(g.experiments, m, color=COLS[s], label=NAMES[s], lw=2.2 if s.startswith("gpk") else 1.4, ls="--" if s == "oracle" else "-")
        if s != "oracle":
            a.fill_between(g.experiments, m - half, m + half, color=COLS[s], alpha=0.15, lw=0)
    a.set_xlabel("experiments run (including 50 seed genes)"); a.set_ylabel("fraction of available hits found")
    a.set_title("A1. Hit finding, top 10% noise-corrected effect", loc="left", fontsize=10); a.grid(alpha=0.25)
    a.legend(fontsize=7, frameon=False)

    a = ax[0, 1]
    t = table[table.hitdef == "corr_decile"].set_index("strategy")
    order = [s for s in ["random", "expr_high", "gp_exploit", "gp_ucb", "h_depmap_nomyeloid", "h_depmap_all", "h_complex", "h_string", "h_composite",
                         "gpk_exploit", "gpk_ucb", "oracle"] if s in t.index]
    w = 0.27
    for j, b in enumerate(BUDGETS):
        y = np.arange(len(order)) + (j - 1) * w
        v = t.loc[order, f"enrich@{b}"].to_numpy()
        a.barh(y, v, height=w, label=f"{b} experiments", alpha=0.85)
    a.set_yticks(range(len(order))); a.set_yticklabels([NAMES[s] for s in order], fontsize=7); a.invert_yaxis()
    a.axvline(1, color="k", lw=0.6); a.set_xlabel("enrichment over random (hits found / expected by chance)")
    a.set_title("A2. Enrichment at 100 / 200 / 500 experiments", loc="left", fontsize=10); a.legend(fontsize=7, frameon=False); a.grid(alpha=0.25, axis="x")

    a = ax[0, 2]
    abl = [s for s in t.index if s.startswith("gpk_with_") or s.startswith("gpk_without_") or s in ("gpk_only", "gpk_noresp", "gpk_exploit", "gpk_exploit_depmap_all")]
    abl = sorted(abl, key=lambda s: t.loc[s, "auc"])
    a.errorbar(t.loc[abl, "auc"], range(len(abl)), xerr=[t.loc[abl, "auc"] - t.loc[abl, "auc_lo"], t.loc[abl, "auc_hi"] - t.loc[abl, "auc"]], fmt="o", ms=4, capsize=2, color="#7570b3")
    a.set_yticks(range(len(abl))); a.set_yticklabels(abl, fontsize=7)
    if PREVIOUS_BEST_MODEL in t.index:
        a.axvline(t.loc[PREVIOUS_BEST_MODEL, "auc"], color="#1b9e77", ls=":", label="no-knowledge GP exploit")
    a.axvline(t.loc["random", "auc"], color="#7f7f7f", ls=":", label="random"); a.legend(fontsize=7, frameon=False)
    a.set_xlabel("AUC (mean, 95% interval)"); a.set_title("A3. Ablation: which source carries the gain", loc="left", fontsize=10); a.grid(alpha=0.25, axis="x")

    for a, key, title in [(ax[1, 0], "test_rel_err_denoised", "B1. Held-out test genes (knowledge evaluator)"),
                          (ax[1, 1], "untested_rel_err_denoised", "B2. Genes still untested (selection-confounded)")]:
        e = err_curves[err_curves.evaluator == "k_"]
        for s, col in [("random", "#7f7f7f"), ("expr_high", "#d95f02"), ("kcenter", "#66a61e"), ("kb_kcenter", "#a6761d"), ("gp_uncertainty", "#1f78b4"),
                       ("gpk_uncertainty", "#e7298a"), ("gpk_exploit", "#7570b3"), ("h_composite", "#e6ab02")]:
            g = e[e.strategy == s].sort_values("experiments")
            if len(g):
                m, half = g[f"{key}_mean"].to_numpy(), 1.96 * g[f"{key}_std"].to_numpy() / np.sqrt(g[f"{key}_count"].to_numpy())
                a.plot(g.experiments, m, color=col, label=s, lw=2 if s.startswith("gpk") else 1.3)
                a.fill_between(g.experiments, m - half, m + half, color=col, alpha=0.12, lw=0)
        if key.startswith("test"):
            o = err_curves[(err_curves.evaluator == "") & (err_curves.strategy == "random")].sort_values("experiments")
            if len(o):
                a.plot(o.experiments, o[f"{key}_mean"], "k:", lw=1, label="random, original evaluator (no knowledge)")
        a.set_xlabel("experiments run"); a.set_ylabel("unexplained signal energy (denoised)"); a.set_title(title, loc="left", fontsize=10)
        a.grid(alpha=0.25); a.legend(fontsize=6.5, frameon=False)

    a = ax[1, 2]
    r = rel_a[rel_a.strategy == "gpk_ucb"]
    if len(r):
        lim = max(r.pred_sd.max(), r.rms_error.max()) * 1.2
        a.plot([0, lim], [0, lim], "k:", lw=1, label="calibrated")
        a.plot(r.pred_sd, r.rms_error, "o-", color="#e7298a", label="GP+UCB with knowledge")
        a.set_xlim(0, lim); a.set_ylim(0, lim); a.legend(fontsize=8, frameon=False)
        cs = calib_a[(calib_a.strategy == "gpk_ucb") & (calib_a.subset == "all_untested")]
        if len(cs):
            cs = cs.iloc[0]
            a.text(0.03, 0.97, f"68% interval covers {cs.coverage68:.0%}, 95% covers {cs.coverage95:.0%}\nrank corr(sd, |error|) = {cs.spearman_sd_abs_err:.2f}\nrank corr(mean, truth) = {cs.spearman_mu_y:.2f}",
                   transform=a.transAxes, va="top", fontsize=8)
    a.set_xlabel("predicted sd (quintile bins)"); a.set_ylabel("RMS actual error"); a.set_title("C. Calibration (hits model, untested genes)", loc="left", fontsize=10)
    a.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def flag_suspect_sources(diag: dict, threshold: float = 0.7) -> dict[str, float]:
    """Sources whose scalar score is suspiciously close to the screen's own outcome (|Spearman| >= threshold).

    A gene-level knowledge base cannot leak *which genes were revealed*, so the leakage test cannot catch a source that was
    derived from the screen itself; this check is the evaluation-side guard (a high value means "inspect the source").
    """
    return {k: v["rho"] for k, v in diag["spearman_with_corrected_magnitude"].items()
            if isinstance(v, dict) and "rho" in v and abs(v["rho"]) >= threshold}


def run_controls(screen: SingleScreen, kb: KnowledgeBase, out_dir: str | Path, old_dir: str | Path, *, n_seeds: int | None = None,
                 workers: int | None = None) -> dict:
    """Controls added after the protocol was frozen (reported as such). (1) The same knowledge strategies with the knowledge
    shuffled across genes: a gain that survives this is not about the genes. (2) Cheaper models than the GP on the same
    features (ridge, random forest): how much of the model's edge over the rules needs a Gaussian process.
    Hit metrics only; same seeds and splits as the main run."""
    from copy import deepcopy

    from . import metrics as M
    from .knowledge import shuffled_copy
    from .knowledge_strategies import GPKnowledge, KBComposite, KBRule

    out, old = Path(out_dir), Path(old_dir)
    seeds = list(range(n_seeds or len(PROTOCOL_KNOWLEDGE["report_seeds"])))
    sk = shuffled_copy(kb, seed=12345)
    strategies = [GPKnowledge("gpk_exploit_shuffled"), KBComposite("h_composite_shuffled", knowledge_rules()[6].parts),
                  KBRule("h_depmap_nomyeloid_shuffled", knowledge_rules()[0].key, -1),
                  GPKnowledge("gpk_noresp_shuffled", use_response=False)]
    cheap = [GPKnowledge("ridgek_exploit", model="ridge"), GPKnowledge("rfk_exploit", model="rf"),
             GPKnowledge("ridgek_noresp", model="ridge", use_response=False)]
    traces = run_jobs(screen, sk, [(s, sd, False) for s in strategies for sd in seeds], workers=workers)
    traces += run_jobs(screen, kb, [(s, sd, False) for s in cheap for sd in seeds], workers=workers)
    runs, _ = GB.summarise_hits([t for t in traces], GB.hit_flags(screen))
    n_pool = len(traces[0].pool_global)
    runs = enrichment_columns(runs[runs.strategy != "oracle"], n_pool)
    main = pd.read_csv(out / "know_hit_runs.csv")
    both = pd.concat([main, runs], ignore_index=True)
    paired = GB.paired(both, {"auc": True, f"enrich@{BUDGETS[-1]}": True},
                       [("gpk_exploit", "gpk_exploit_shuffled"), ("gpk_exploit_shuffled", "random"), ("gpk_exploit_shuffled", "gp_exploit"),
                        ("gpk_exploit_shuffled", "gp_exploit_ctrl_only"), ("h_composite", "h_composite_shuffled"),
                        ("h_composite_shuffled", "random"), ("h_depmap_nomyeloid", "h_depmap_nomyeloid_shuffled"),
                        ("gpk_noresp", "gpk_noresp_shuffled"), ("gpk_exploit", "ridgek_exploit"), ("gpk_exploit", "rfk_exploit"),
                        ("ridgek_exploit", "h_composite"), ("rfk_exploit", "h_composite"), ("ridgek_exploit", "gp_exploit"),
                        ("gpk_noresp", "ridgek_noresp"), ("ridgek_noresp", "h_composite")], ["hitdef"])
    rows = []
    for (hd, s), g in runs.groupby(["hitdef", "strategy"]):
        row = {"hitdef": hd, "strategy": s, "n_seeds": len(g)}
        for m in ("auc", *[f"enrich@{b}" for b in BUDGETS]):
            row[m], row[f"{m}_lo"], row[f"{m}_hi"] = M.mean_ci(g[m])
        rows.append(row)
    summ = pd.DataFrame(rows)
    summ.to_csv(out / "know_controls_summary.csv", index=False)
    paired.to_csv(out / "know_controls_paired.csv", index=False)
    runs.to_csv(out / "know_controls_runs.csv", index=False)
    return {"summary": summ, "paired": paired}

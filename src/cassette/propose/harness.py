"""Public harness: replay a historical screen against *your* proposer and get the same tables, intervals, plot and
leakage check the built-in strategies get.

A proposer is any object with a ``name`` and a ``propose(view, k, rng)`` method (or a function wrapped by
:func:`as_proposer` / the :func:`proposer` decorator). ``view`` is the only thing it sees: for a single-perturbation
screen a :class:`~cassette.propose.gene_campaign.GeneView` (control-cell data, the candidate gene names, the profiles
revealed so far, optionally a public knowledge base); for a pair screen a :class:`~cassette.propose.campaign.View`.
It returns ``k`` indices into the candidate pool. The harness reveals them, repeats until the budget is spent and
scores the whole history against the hidden truth.

    from cassette.propose.harness import evaluate, as_proposer
    report = evaluate(screen, [MyProposer()], seeds=30, out_dir="results/mine")
    print(report.to_markdown())

Run :func:`check_no_leakage` yourself or let :func:`evaluate` do it (it refuses to report a proposer that fails when
``strict=True``). What the check can and cannot catch is written in its docstring.
"""

from __future__ import annotations

import copy
import json
import os
import pickle
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import gene_benchmark as GB
from . import metrics as M
from .campaign import Campaign, run_campaign
from .data import PairScreen
from .gene_campaign import GeneCampaign, GeneTrace, run_gene_campaign
from .singles import SingleScreen


class LeakageError(RuntimeError):
    """A proposer's output depends on information it should not have."""


# ---------------------------------------------------------------------------------------------------------
# proposers
# ---------------------------------------------------------------------------------------------------------
class _FunctionProposer:
    last_prediction = None

    def __init__(self, fn, name: str | None = None):
        self.fn, self.name = fn, name or getattr(fn, "__name__", "proposer")

    def propose(self, view, k, rng):
        return self.fn(view, k, rng)


def as_proposer(fn, name: str | None = None):
    """Wrap ``fn(view, k, rng) -> indices`` as a proposer. Wrapped lambdas and closures cannot be pickled: use ``workers=1``."""
    return _FunctionProposer(fn, name)


def proposer(name: str | None = None):
    """Decorator form of :func:`as_proposer`."""
    def wrap(fn):
        return _FunctionProposer(fn, name or fn.__name__)
    return wrap


def _check_interface(p) -> None:
    if not isinstance(getattr(p, "name", None), str) or not p.name:
        raise TypeError(f"{p!r}: a proposer needs a non-empty string attribute `name`")
    if not callable(getattr(p, "propose", None)):
        raise TypeError(f"{p.name}: a proposer needs a method propose(view, k, rng) returning k candidate indices")


# ---------------------------------------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------------------------------------
@dataclass
class ReplaySettings:
    n_seed: int
    batch_size: int
    budget: int
    test_fraction: float
    budgets: list[int]
    standard: bool = True          # the protocol of the published benchmarks (only for the matching screen size)
    primary: str = "corr_decile"   # hit definition / objective reported first

    @classmethod
    def for_screen(cls, screen, **override) -> "ReplaySettings":
        if isinstance(screen, PairScreen):
            s = cls(10, 5, screen.n_pairs, 0.0, [20, 30, 50], True, "interaction")
        else:
            n_pool = int(round(screen.n_perts * 0.8))
            if screen.n_perts >= 1500:
                P = GB.PROTOCOL_GENES
                s = cls(P["n_seed_genes"], P["batch_size"], P["budget"], P["test_fraction"], [100, 200, 500], True)
            else:                   # scale to the screen: seed 2.5% of the candidates, ~10 rounds to 25% of them
                batch = max(5, int(round(0.025 * n_pool)))
                budget = max(4 * batch, int(round(0.25 * n_pool / batch)) * batch)
                snap = lambda x: max(2 * batch, int(round(x / batch)) * batch)  # noqa: E731
                s = cls(batch, batch, budget, 0.2, sorted({snap(0.2 * budget), snap(0.4 * budget), budget}), False)
        for k, v in override.items():
            if v is not None:
                setattr(s, k, v)
                if k in ("n_seed", "batch_size", "budget", "test_fraction"):
                    s.standard = False
        return s


# ---------------------------------------------------------------------------------------------------------
# leakage check
# ---------------------------------------------------------------------------------------------------------
@dataclass
class LeakageReport:
    proposer: str
    passed: bool
    rounds_checked: int
    problems: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"{self.proposer}: " + ("no dependence on hidden data found" if self.passed else "FAILED: " + "; ".join(self.problems))


def _clone(p):
    try:
        return copy.deepcopy(p)
    except Exception:       # a proposer that cannot be copied is compared against itself (state may then show up as a false alarm)
        return p


def _gene_campaign(screen: SingleScreen, kb, n_seed: int, test_fraction: float, seed: int = 0) -> GeneCampaign:
    rng = np.random.default_rng(seed)
    perm = rng.permutation(screen.n_perts)
    n_test = int(round(test_fraction * screen.n_perts))
    test, pool = np.sort(perm[:n_test]), np.sort(perm[n_test:])
    return GeneCampaign(screen, rng.choice(len(pool), n_seed, replace=False), pool, test, kb=kb)


def check_no_leakage(proposer_, screen, *, kb=None, rounds: int = 3, batch_size: int | None = None, n_seed: int | None = None,
                     objective: str = "interaction", seed: int = 0) -> LeakageReport:
    """Does the proposer's output depend on anything but the allowed view?

    Runs the proposer for a few rounds on the real campaign and on a copy in which **every unrevealed (and held-out)
    profile, value and cell count is replaced by garbage**, with identical random numbers, and requires identical proposals
    (and identical ``last_prediction`` if it exposes one). Also checks the output is ``k`` distinct candidate indices.

    Catches: reading the hidden truth through the view or the campaign, via any route that goes through that data.
    Does not catch: a proposer that opens the screen's files itself, reads module-level state, or uses a knowledge base
    built from the screen (a gene-level knowledge base cannot leak *which* genes were revealed; audit it with
    ``cassette.propose.knowledge_benchmark.knowledge_diagnostics``).
    """
    _check_interface(proposer_)
    problems: list[str] = []
    if isinstance(screen, PairScreen):
        seed_idx = np.random.default_rng([seed, 0]).choice(screen.n_pairs, size=n_seed or 10, replace=False)
        camp = Campaign(screen, objective, seed_idx)
        k = batch_size or 5
    else:
        s = ReplaySettings.for_screen(screen)
        camp = _gene_campaign(screen, kb, n_seed or min(s.n_seed, max(5, screen.n_perts // 20)), s.test_fraction, seed)
        k = batch_size or min(s.batch_size, 8)
    for rnd in range(rounds):
        garbage = camp.scrambled_copy(np.random.default_rng([seed, 99, rnd]))
        a, b = _clone(proposer_), _clone(proposer_)
        p1 = np.asarray(a.propose(camp.view(), k, np.random.default_rng([seed, 1, rnd])))
        p2 = np.asarray(b.propose(garbage.view(), k, np.random.default_rng([seed, 1, rnd])))
        cand = set(camp.view().candidate_idx.tolist())
        if len(p1) != k or len(set(p1.tolist())) != k or not set(p1.tolist()) <= cand:
            problems.append(f"round {rnd}: returned {p1.tolist()[:10]}; expected {k} distinct untested candidate indices")
            break
        if not np.array_equal(p1, p2):
            problems.append(f"round {rnd}: proposals change when unrevealed data is replaced by garbage")
        pr1, pr2 = getattr(a, "last_prediction", None), getattr(b, "last_prediction", None)
        if pr1 is not None and pr2 is not None and not all(np.allclose(x, y) for x, y in zip(pr1, pr2)):
            problems.append(f"round {rnd}: predicted mean/sd change when unrevealed data is replaced by garbage")
        camp.reveal(p1)
    return LeakageReport(proposer_.name, not problems, rounds, problems)


# ---------------------------------------------------------------------------------------------------------
# running
# ---------------------------------------------------------------------------------------------------------
_CTX: dict = {}


def _init(ctx: dict) -> None:
    _CTX.clear()
    _CTX.update(ctx)
    os.environ["OMP_NUM_THREADS"] = "1"


def _one(job):
    strategy, seed = job
    c = _CTX
    s: ReplaySettings = c["settings"]
    if isinstance(c["screen"], PairScreen):
        return run_campaign(c["screen"], strategy, s.primary, seed, n_seed=s.n_seed, batch_size=s.batch_size, record_predictions=True)
    tr = run_gene_campaign(c["screen"], strategy, seed, n_seed=s.n_seed, batch_size=s.batch_size, budget=s.budget,
                           test_fraction=s.test_fraction, evaluate=c["untested_error"], kb=c["kb"])
    if tr.profile_calib:
        from .knowledge_benchmark import _compress_calibration
        _compress_calibration(tr)
    return tr


def default_baselines(screen, kb=None) -> list:
    """The reference strategies a proposer is compared with: random, a cheap heuristic and the knowledge-free GP."""
    if isinstance(screen, PairScreen):
        from .strategies import ModelStrategy, RandomStrategy, TopSinglesStrategy
        return [RandomStrategy(), TopSinglesStrategy(), ModelStrategy("gp", "mean", name="gp_exploit")]
    from .gene_strategies import ExprHigh, GeneRandom, GPMagnitude
    out = [GeneRandom(), ExprHigh(), GPMagnitude("gp", "mean", name="gp_exploit")]
    if kb is not None:
        from .knowledge_strategies import GPKnowledge, KBComposite
        out += [KBComposite("h_composite", [("depmap_nomyeloid_mean", -1), ("complex_max_size", 1), ("string_degree", 1)]),
                GPKnowledge("gpk_exploit")]
    return out


def _hit_row(x: np.ndarray, found: np.ndarray, avail: int, n_pool: int, budgets: list[int]) -> dict:
    frac = found / max(avail, 1)
    row = {"auc": float(np.trapezoid(frac, x) / (x[-1] - x[0]))}
    for b in budgets:
        j = np.searchsorted(x, b, side="right") - 1
        if j < 0:
            row[f"hits@{b}"] = row[f"enrich@{b}"] = float("nan")
            continue
        row[f"hits@{b}"] = float(frac[j])
        row[f"enrich@{b}"] = float(frac[j] / (x[j] / n_pool))
    return row


def summarise(traces, screen, settings: ReplaySettings) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-run hit metrics (every hit definition) with the clairvoyant oracle added, plus mean curves."""
    rows, curves = [], []
    pair = isinstance(screen, PairScreen)
    flags = None if pair else GB.hit_flags(screen)
    seen_oracle = set()
    for tr in traces:
        if pair:
            items = [(tr.objective, np.asarray(tr.experiments), np.asarray(tr.hits, float), tr.n_hits_total, screen.n_pairs)]
        else:
            order = np.asarray(tr.order_global)
            x = np.asarray(tr.experiments)
            items = [(d, x, np.array([f[order[:n]].sum() for n in x], float), int(f[tr.pool_global].sum()), len(tr.pool_global)) for d, f in flags.items()]
        for setting, x, found, avail, n_pool in items:
            rows.append({"strategy": tr.strategy, "seed": tr.seed, "setting": setting, "n_hits": avail,
                         **_hit_row(x, found, avail, n_pool, settings.budgets)})
            curves += [{"strategy": tr.strategy, "seed": tr.seed, "setting": setting, "experiments": int(a), "hit_fraction": float(f / avail)}
                       for a, f in zip(x, found)]
            if (tr.seed, setting) not in seen_oracle:       # same seed set for every strategy -> one oracle per seed
                seen_oracle.add((tr.seed, setting))
                of = np.minimum(avail, found[0] + (x - x[0]))
                rows.append({"strategy": "oracle", "seed": tr.seed, "setting": setting, "n_hits": avail, **_hit_row(x, of.astype(float), avail, n_pool, settings.budgets)})
                curves += [{"strategy": "oracle", "seed": tr.seed, "setting": setting, "experiments": int(a), "hit_fraction": float(f / avail)} for a, f in zip(x, of)]
    return pd.DataFrame(rows), pd.DataFrame(curves)


def _summary_table(runs: pd.DataFrame, settings: ReplaySettings) -> pd.DataFrame:
    cols = ["auc"] + [f"hits@{b}" for b in settings.budgets] + [f"enrich@{b}" for b in settings.budgets]
    out = []
    for (setting, strat), g in runs.groupby(["setting", "strategy"], sort=False):
        row = {"setting": setting, "strategy": strat, "n_seeds": len(g)}
        for m in cols:
            mean, lo, hi = M.mean_ci(g[m].dropna()) if g[m].notna().any() else (np.nan,) * 3
            row[m], row[f"{m}_lo"], row[f"{m}_hi"] = mean, lo, hi
        out.append(row)
    return pd.DataFrame(out)


def _gap_table(runs: pd.DataFrame, settings: ReplaySettings) -> pd.DataFrame:
    """Share of the random-to-oracle gap each strategy closes, per seed, with a 95% interval."""
    out = []
    for setting, g in runs.groupby("setting"):
        rnd, orc = g[g.strategy == "random"].set_index("seed"), g[g.strategy == "oracle"].set_index("seed")
        if not len(rnd):
            continue
        for s, gs in g.groupby("strategy"):
            if s in ("random", "oracle"):
                continue
            gs = gs.set_index("seed")
            row = {"setting": setting, "strategy": s}
            for m in ["auc"] + [f"enrich@{b}" for b in settings.budgets]:
                frac = ((gs[m] - rnd[m]) / (orc[m] - rnd[m])).replace([np.inf, -np.inf], np.nan).dropna()
                if len(frac):
                    row[f"gap_closed_{m}"], row[f"gap_closed_{m}_lo"], row[f"gap_closed_{m}_hi"] = M.mean_ci(frac)
            out.append(row)
    return pd.DataFrame(out)


@dataclass
class HarnessReport:
    settings: ReplaySettings
    screen_name: str
    runs: pd.DataFrame
    summary: pd.DataFrame
    paired: pd.DataFrame
    gap: pd.DataFrame
    curves: pd.DataFrame
    leakage: dict[str, LeakageReport]
    calibration: pd.DataFrame
    reliability: pd.DataFrame
    untested_error: pd.DataFrame | None = None
    notes: list[str] = field(default_factory=list)
    proposers: list[str] = field(default_factory=list)
    baselines: list[str] = field(default_factory=list)

    def primary_table(self) -> pd.DataFrame:
        return self.summary[self.summary.setting == self.settings.primary].drop(columns="setting")

    def to_markdown(self) -> str:
        s = self.settings
        t = self.primary_table().set_index("strategy")
        lines = [f"# Replay of `{self.screen_name}`", "",
                 f"Settings: {s.n_seed} seed experiments, batches of {s.batch_size}, budget {s.budget}, "
                 f"{'standard published protocol' if s.standard else '**non-standard protocol**'}; "
                 f"{int(t.n_seeds.max())} seeds; primary hit definition `{s.primary}`. Intervals are 95% t-intervals over seeds only: "
                 "they do not cover other screens, pools or protocols.", "", "## Leakage check", ""]
        lines += [f"* {r}" for r in self.leakage.values()] or ["* (not run)"]
        lines += ["", "## Hit finding", "", "AUC = area under the fraction-of-hits-found curve, normalised; enrichment = hits found / expected by chance.", ""]
        head = ["strategy", "AUC"] + [f"hits@{b}" for b in s.budgets] + [f"enrichment@{s.budgets[-1]}"]
        lines += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        order = [x for x in t.index if x not in ("oracle",)] + (["oracle"] if "oracle" in t.index else [])
        for name in order:
            r = t.loc[name]
            cells = [name + (" *(yours)*" if name in self.proposers else ""), f"{r.auc:.3f} ({r.auc_lo:.3f}-{r.auc_hi:.3f})"]
            cells += [f"{r[f'hits@{b}']:.1%}" for b in s.budgets]
            cells += [f"{r[f'enrich@{s.budgets[-1]}']:.2f}"]
            lines.append("| " + " | ".join(cells) + " |")
        p = self.paired[self.paired.setting == s.primary] if len(self.paired) else self.paired
        if len(p):
            lines += ["", "## Paired differences in AUC (per seed, same seed set and split)", "", "| a | b | a - b (95% interval) | a better in |", "|---|---|---|---|"]
            for _, r in p[p.metric == "auc"].iterrows():
                lines.append(f"| {r.a} | {r.b} | {r['diff']:+.3f} ({r.lo:+.3f} to {r.hi:+.3f}) | {r.a_better_frac:.0%} of {int(r.n)} seeds |")
        g = self.gap[self.gap.setting == s.primary] if len(self.gap) else self.gap
        if len(g):
            lines += ["", "## Share of the random-to-oracle gap closed (AUC)", ""]
            lines += [f"* {r.strategy}: {r.gap_closed_auc:.0%} ({r.gap_closed_auc_lo:.0%} to {r.gap_closed_auc_hi:.0%})" for _, r in g.iterrows()]
        if len(self.calibration):
            lines += ["", "## Uncertainty calibration (strategies that expose `last_prediction`)", ""]
            for _, r in self.calibration[self.calibration.subset == "all_untested"].iterrows():
                lines.append(f"* {r.strategy}: 68% intervals cover {r.coverage68:.0%}, 95% cover {r.coverage95:.0%}; rank corr(sd, |error|) = {r.spearman_sd_abs_err:.2f}")
        if self.notes:
            lines += ["", "## Notes", ""] + [f"* {n}" for n in self.notes]
        return "\n".join(lines) + "\n"

    def save(self, out_dir: str | Path) -> Path:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        self.runs.to_csv(out / "replay_runs.csv", index=False)
        self.summary.to_csv(out / "replay_summary.csv", index=False)
        self.paired.to_csv(out / "replay_paired_differences.csv", index=False)
        self.gap.to_csv(out / "replay_gap_closed.csv", index=False)
        self.calibration.to_csv(out / "replay_calibration.csv", index=False)
        if self.untested_error is not None:
            self.untested_error.to_csv(out / "replay_untested_error.csv", index=False)
        (out / "replay_leakage.json").write_text(json.dumps({k: asdict(v) for k, v in self.leakage.items()}, indent=2))
        (out / "replay_settings.json").write_text(json.dumps({"settings": asdict(self.settings), "screen": self.screen_name,
                                                              "proposers": self.proposers, "baselines": self.baselines, "notes": self.notes}, indent=2))
        (out / "replay_report.md").write_text(self.to_markdown())
        plot_report(self, out / "replay.png")
        return out


def evaluate(screen, proposers, *, baselines="default", seeds: int | list[int] = 30, kb=None, settings: ReplaySettings | None = None,
             out_dir: str | Path | None = None, workers: int | None = None, strict: bool = True,
             untested_error: bool = False) -> HarnessReport:
    """Replay ``screen`` for every proposer (and the baselines) over ``seeds`` random starts and report.

    * ``screen``: a :class:`SingleScreen` (which gene to perturb next) or a :class:`PairScreen` (which pair next).
    * ``proposers``: objects with ``name`` and ``propose(view, k, rng)``; see the module docstring.
    * ``baselines``: ``"default"`` (random, heuristic, knowledge-free GP), ``None``/``[]`` or your own list.
    * ``kb``: optional public :class:`~cassette.propose.knowledge.KnowledgeBase` exposed through ``view.kb``.
    * ``untested_error``: also score how well a profile model trained on the revealed genes predicts held-out genes
      (single-gene screens; slower).
    * ``strict``: raise :class:`LeakageError` instead of reporting a proposer whose leakage check failed.
    """
    proposers = list(proposers)
    for p in proposers:
        _check_interface(p)
    base = default_baselines(screen, kb) if baselines == "default" else list(baselines or [])
    names = [p.name for p in proposers + base]
    if len(set(names)) != len(names) or "oracle" in names:
        raise ValueError(f"strategy names must be unique and not 'oracle': {names}")
    settings = settings or ReplaySettings.for_screen(screen)
    seed_list = list(range(seeds)) if isinstance(seeds, int) else list(seeds)
    notes = []
    leak = {p.name: check_no_leakage(p, screen, kb=kb) for p in proposers}
    bad = [r for r in leak.values() if not r.passed]
    if bad and strict:
        raise LeakageError("; ".join(str(r) for r in bad))
    if bad:
        notes.append("LEAKAGE CHECK FAILED for " + ", ".join(r.proposer for r in bad) + ": their numbers are not valid results.")
    if not settings.standard:
        notes.append("Non-standard protocol (screen size or user override): numbers are not comparable with the published benchmarks.")
    if not isinstance(screen, PairScreen) and screen.n_perts < 300:
        notes.append(f"Only {screen.n_perts} perturbations: the held-out and candidate pools are small and intervals wide.")

    strategies = base + proposers
    jobs = [(s, sd) for s in strategies for sd in seed_list]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers > 1:
        try:
            pickle.dumps(strategies)
        except Exception as e:      # closures / classes defined in __main__
            notes.append(f"Proposers could not be sent to worker processes ({type(e).__name__}); ran in one process.")
            workers = 1
    t0 = time.time()
    ctx = {"screen": screen, "kb": kb, "settings": settings, "untested_error": untested_error}
    if workers == 1:
        _init(ctx)
        traces = [_one(j) for j in jobs]
    else:
        with ProcessPoolExecutor(workers, initializer=_init, initargs=(ctx,)) as ex:
            traces = list(ex.map(_one, jobs, chunksize=1))
    runs, curves = summarise(traces, screen, settings)
    summary = _summary_table(runs, settings)
    mine, others = [p.name for p in proposers], [b.name for b in base] + ["oracle"]
    hb = settings.budgets
    pairs = [(m, o) for m in mine for o in others if o != "oracle"] + [(a, b) for i, a in enumerate(mine) for b in mine[i + 1:]]
    paired = GB.paired(runs, {"auc": True, f"hits@{hb[-1]}": True, f"enrich@{hb[-1]}": True}, pairs, ["setting"]) if pairs else pd.DataFrame()
    gap = _gap_table(runs, settings)
    calib, rel = (GB.calibration_a(traces) if any(t.predictions for t in traces) else (pd.DataFrame(), pd.DataFrame()))
    err = None
    if untested_error and not isinstance(screen, PairScreen):
        rows = [{"strategy": t.strategy, "seed": t.seed, **ev} for t in traces for ev in t.model_eval]
        err = pd.DataFrame(rows)
    notes.append(f"{len(jobs)} campaigns in {time.time() - t0:.0f}s.")
    rep = HarnessReport(settings, getattr(screen, "name", "screen"), runs, summary, paired, gap, curves, leak, calib, rel, err, notes,
                        mine, [b.name for b in base])
    rep.curve_means = curves.groupby(["setting", "strategy", "experiments"]).hit_fraction.agg(["mean", "std", "count"]).reset_index()
    if out_dir:
        rep.save(out_dir)
    return rep


def plot_report(rep: HarnessReport, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    s = rep.settings
    cm = getattr(rep, "curve_means", None)
    if cm is None:
        cm = rep.curves.groupby(["setting", "strategy", "experiments"]).hit_fraction.agg(["mean", "std", "count"]).reset_index()
    fig, ax = plt.subplots(1, 3, figsize=(16, 4.8))
    names = list(dict.fromkeys(rep.summary[rep.summary.setting == s.primary].strategy))
    cmap = plt.get_cmap("tab10")
    colour = {n: ("#000000" if n == "oracle" else "#7f7f7f" if n == "random" else cmap(i % 10)) for i, n in enumerate(names)}
    a = ax[0]
    for n in names:
        g = cm[(cm.setting == s.primary) & (cm.strategy == n)].sort_values("experiments")
        m, half = g["mean"].to_numpy(), 1.96 * g["std"].fillna(0).to_numpy() / np.sqrt(g["count"].to_numpy())
        a.plot(g.experiments, m, color=colour[n], label=n + (" (yours)" if n in rep.proposers else ""), lw=2.4 if n in rep.proposers else 1.3,
               ls="--" if n == "oracle" else "-")
        if n != "oracle":
            a.fill_between(g.experiments, m - half, m + half, color=colour[n], alpha=0.13, lw=0)
    a.set_xlabel("experiments run"); a.set_ylabel("fraction of hits found"); a.set_title(f"Hits found ({s.primary})", loc="left", fontsize=10)
    a.grid(alpha=0.25); a.legend(fontsize=7, frameon=False)
    a = ax[1]
    t = rep.summary[rep.summary.setting == s.primary].set_index("strategy")
    t = t.loc[[n for n in names if n != "oracle"]].sort_values("auc")
    a.errorbar(t.auc, range(len(t)), xerr=[t.auc - t.auc_lo, t.auc_hi - t.auc], fmt="o", ms=4, capsize=2, color="#444444")
    a.set_yticks(range(len(t))); a.set_yticklabels(t.index, fontsize=8)
    if "oracle" in set(rep.summary.strategy):
        a.axvline(rep.summary[(rep.summary.setting == s.primary) & (rep.summary.strategy == "oracle")].auc.iloc[0], color="k", ls=":", label="oracle")
        a.legend(fontsize=7, frameon=False)
    a.set_xlabel("AUC (mean, 95% interval)"); a.set_title("Area under the curve", loc="left", fontsize=10); a.grid(alpha=0.25, axis="x")
    a = ax[2]
    p = rep.paired[(rep.paired.setting == s.primary) & (rep.paired.metric == "auc")] if len(rep.paired) else rep.paired
    if len(p):
        lab = [f"{r.a} - {r.b}" for _, r in p.iterrows()]
        a.errorbar(p["diff"], range(len(p)), xerr=[p["diff"] - p.lo, p.hi - p["diff"]], fmt="o", ms=4, capsize=2, color="#1b7f5f")
        a.axvline(0, color="k", lw=0.8)
        a.set_yticks(range(len(p))); a.set_yticklabels(lab, fontsize=7)
    a.set_xlabel("difference in AUC (a - b)"); a.set_title("Paired differences", loc="left", fontsize=10); a.grid(alpha=0.25, axis="x")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)

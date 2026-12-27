"""Simulated discovery loop over single-gene perturbations, with a hard information barrier.

A :class:`GeneCampaign` owns the hidden truth (every perturbation's profile and cell count). Strategies get a
:class:`GeneView`: control-cell data, the *names* of the candidate genes and the profiles revealed so far.
A random ``test_fraction`` of the perturbations is held out per seed: never proposable, never revealed, used only
by the harness to measure how well a model trained on the revealed genes predicts unseen perturbations.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .gene_features import PublicData, corrected_magnitude, gene_features, objective_value, public_from_screen
from .gene_models import ProfileGP
from .singles import SingleScreen


@dataclass(frozen=True)
class GeneView:
    """Everything a strategy may use at one point in a campaign."""

    pub: PublicData
    genes: tuple[str, ...]               # candidate pool (held-out test genes are not listed)
    target_idx: np.ndarray               # column of each candidate gene in pub.genes_all (-1 = not measured in controls)
    revealed_idx: np.ndarray             # indices into ``genes``, in reveal order
    revealed_deltas: np.ndarray          # (n_rev, n_genes_all) all-gene delta profiles
    revealed_n_cells: np.ndarray
    kb: object | None = None             # optional public prior knowledge (cassette.propose.knowledge.KnowledgeBase); gene-level only

    @property
    def n_pool(self) -> int:
        return len(self.genes)

    @property
    def candidate_idx(self) -> np.ndarray:
        m = np.ones(self.n_pool, dtype=bool)
        m[self.revealed_idx] = False
        return np.flatnonzero(m)

    def revealed_profiles(self) -> np.ndarray:
        return self.revealed_deltas[:, self.pub.panel_idx]

    def revealed_values(self) -> np.ndarray:
        """Objective (log1p noise-corrected magnitude) of the revealed perturbations."""
        return objective_value(self.revealed_profiles(), self.revealed_n_cells, self.pub)

    def features(self, tidx: np.ndarray, use_response: bool = True) -> np.ndarray:
        return gene_features(self.pub, self.revealed_deltas, tidx, use_response=use_response)

    def knowledge_features(self, names, sources) -> np.ndarray:
        """Public prior-knowledge features of genes, looked up by name. Needs a knowledge base on the campaign."""
        if self.kb is None:
            raise ValueError("this campaign was started without a knowledge base")
        return self.kb.features(list(names), list(sources))

    def features_with(self, tidx: np.ndarray, names, *, use_control: bool = True, use_response: bool = True,
                      sources=()) -> np.ndarray:
        """Control-cell features, revealed-profile features and knowledge blocks, each switchable (for ablations)."""
        from .gene_features import control_features, response_features

        parts = []
        if use_control:
            parts.append(control_features(self.pub, tidx))
        if use_response:
            parts.append(response_features(self.pub, self.revealed_deltas, tidx))
        if sources:
            parts.append(self.knowledge_features(names, sources))
        return np.column_stack(parts)


class GeneCampaign:
    def __init__(self, screen: SingleScreen, seed_idx_local: np.ndarray, pool_global: np.ndarray, test_global: np.ndarray,
                 kb=None):
        self.pub = public_from_screen(screen)
        self.kb = kb
        self._pool = np.asarray(pool_global, dtype=int)
        self._test = np.asarray(test_global, dtype=int)
        self._names = [screen.perts[i] for i in self._pool]
        self._target_idx = screen.target_idx[self._pool].copy()
        self._deltas = screen.deltas.copy()              # hidden
        self._ncells = screen.n_cells.copy()             # hidden
        self._test_tidx = screen.target_idx[self._test].copy()
        self._test_names = [screen.perts[i] for i in self._test]
        self._revealed: list[int] = []
        self.reveal(np.asarray(seed_idx_local, dtype=int))

    @property
    def n_pool(self) -> int:
        return len(self._pool)

    @property
    def n_revealed(self) -> int:
        return len(self._revealed)

    def reveal(self, idx: np.ndarray) -> None:
        idx = np.asarray(idx, dtype=int)
        if len(set(idx.tolist())) != len(idx):
            raise ValueError("duplicate genes in one proposal")
        if set(idx.tolist()) & set(self._revealed):
            raise ValueError("gene already tested")
        if idx.size and (idx.min() < 0 or idx.max() >= self.n_pool):
            raise ValueError("proposal outside the candidate pool")
        self._revealed.extend(int(i) for i in idx)

    def view(self) -> GeneView:
        rev = np.array(self._revealed, dtype=int)
        g = self._pool[rev]
        return GeneView(self.pub, tuple(self._names), self._target_idx.copy(), rev.copy(),
                        self._deltas[g].copy(), self._ncells[g].copy(), self.kb)

    # ---- harness-side access to the truth (strategies never get this object) --------------------------
    def truth_values(self, local_idx: np.ndarray) -> np.ndarray:
        g = self._pool[np.asarray(local_idx, dtype=int)]
        return objective_value(self._deltas[g][:, self.pub.panel_idx], self._ncells[g], self.pub)

    def truth_profiles(self, local_idx: np.ndarray | None = None, test: bool = False):
        g = self._test if test else self._pool[np.asarray(local_idx, dtype=int)]
        return self._deltas[g][:, self.pub.panel_idx], self._ncells[g]

    def test_target_idx(self) -> np.ndarray:
        return self._test_tidx

    def test_names(self) -> list[str]:
        return self._test_names

    def scrambled_copy(self, rng: np.random.Generator) -> "GeneCampaign":
        """Same revealed state, garbage in every unrevealed (and held-out) profile. Used by the leakage test."""
        c = object.__new__(GeneCampaign)
        c.pub, c._pool, c._test, c._names = self.pub, self._pool, self._test, self._names
        c.kb, c._test_names = self.kb, self._test_names
        c._target_idx, c._test_tidx, c._revealed = self._target_idx, self._test_tidx, list(self._revealed)
        c._deltas = self._deltas.copy()
        c._ncells = self._ncells.copy()
        hidden = np.concatenate([self._pool[np.setdiff1d(np.arange(self.n_pool), self._revealed)], self._test])
        c._deltas[hidden] = rng.normal(scale=50.0, size=c._deltas[hidden].shape).astype(np.float32)
        c._ncells[hidden] = rng.integers(5, 5000, len(hidden))
        return c


@dataclass
class GeneTrace:
    strategy: str
    seed: int
    n_seed: int
    batch_size: int
    budget: int
    pool_global: np.ndarray
    experiments: list[int] = field(default_factory=list)
    order_global: list[int] = field(default_factory=list)      # perturbation indices in reveal order
    model_eval: list[dict] = field(default_factory=list)       # per round: error of the evaluator model
    predictions: list[dict] = field(default_factory=list)      # per round: strategy's own (mu, sd) vs truth, scalar GP strategies
    profile_calib: list[dict] = field(default_factory=list)    # per round: evaluator sd vs squared error


def evaluate_profile_model(camp: GeneCampaign, seed: int, sources=None) -> tuple[dict, dict]:
    """Fit the fixed evaluator (ProfileGP on all features) on the revealed genes; score it on the held-out test
    genes and on the genes still untested. Harness side only: reads hidden truth, never feeds it back.

    ``sources=None`` is the original evaluator (control + revealed-profile features). A tuple of knowledge sources
    adds those prior-knowledge blocks to the same evaluator."""
    view = camp.view()
    rev, cand = view.revealed_idx, view.candidate_idx
    tidx_all = np.concatenate([view.target_idx, camp.test_target_idx()])
    if sources is None:
        X = view.features(tidx_all)
    else:
        X = view.features_with(tidx_all, list(view.genes) + list(camp.test_names()), sources=sources)
    n_pool = view.n_pool
    model = ProfileGP(seed=seed).fit(X[rev], view.revealed_profiles(), X_scale=X)
    pub = view.pub
    out, calib = {}, {}
    base = view.revealed_profiles().mean(0)
    for name, rows in (("test", np.arange(n_pool, n_pool + len(camp._test))), ("untested", cand)):
        pred, sd = model.predict(X[rows])
        if name == "test":
            truth, ncell = camp.truth_profiles(test=True)
        else:
            truth, ncell = camp.truth_profiles(cand)
        sq = ((pred - truth) ** 2).sum(1)
        energy = (truth ** 2).sum(1)
        floor = (pub.floor_var_sum * (1.0 / ncell + 1.0 / pub.n_ctrl))
        base_sq = ((base - truth) ** 2).sum(1)
        pc = np.array([np.corrcoef(p, t)[0, 1] if p.std() > 0 and t.std() > 0 else 0.0 for p, t in zip(pred, truth)])
        out[name] = {
            "rel_err": float(sq.sum() / energy.sum()),
            "rel_err_denoised": float((sq.sum() - floor.sum()) / max(energy.sum() - floor.sum(), 1e-9)),
            "rel_err_baseline_mean": float(base_sq.sum() / energy.sum()),
            "rel_err_baseline_mean_denoised": float((base_sq.sum() - floor.sum()) / max(energy.sum() - floor.sum(), 1e-9)),
            "mean_gene_corr": float(np.nanmean(pc)),
        }
        calib[name] = {"sd": sd, "sq_err": sq, "floor": floor}
    return out, calib


def run_gene_campaign(screen: SingleScreen, strategy, seed: int, *, n_seed: int = 50, batch_size: int = 50, budget: int = 500,
                      test_fraction: float = 0.2, record_predictions: bool = True, evaluate: bool = True, kb=None,
                      evaluators: dict | None = None) -> GeneTrace:
    """Replay one campaign. ``kb`` is an optional public knowledge base made available to the strategy through its view.
    ``evaluators`` maps a column prefix to the knowledge sources the evaluator adds ({"": None} = the original evaluator,
    the default); every entry is scored at every round and stored with that prefix."""
    evaluators = {"": None} if evaluators is None else evaluators
    n = screen.n_perts
    split_rng = np.random.default_rng([seed, 2])
    perm = split_rng.permutation(n)
    n_test = int(round(test_fraction * n))
    test_global, pool_global = np.sort(perm[:n_test]), np.sort(perm[n_test:])
    seed_idx = np.random.default_rng([seed, 0]).choice(len(pool_global), size=n_seed, replace=False)
    strat_rng = np.random.default_rng([seed, 1])
    camp = GeneCampaign(screen, seed_idx, pool_global, test_global, kb=kb)
    tr = GeneTrace(strategy.name, seed, n_seed, batch_size, budget, pool_global)

    def snapshot(rnd: int) -> None:
        tr.experiments.append(camp.n_revealed)
        if evaluate:
            row, crow = {"experiments": camp.n_revealed}, {"experiments": camp.n_revealed}
            for prefix, srcs in evaluators.items():
                ev, cal = evaluate_profile_model(camp, seed=int(seed) * 1000 + rnd, sources=srcs)
                row.update({f"{prefix}{k}_{m}": v for k, d in ev.items() for m, v in d.items()})
                crow.update({f"{prefix}{k}": v for k, v in cal.items()})
            tr.model_eval.append(row)
            tr.profile_calib.append(crow)

    snapshot(0)
    rnd = 0
    while camp.n_revealed < min(budget, camp.n_pool):
        view = camp.view()
        k = min(batch_size, budget - camp.n_revealed, camp.n_pool - camp.n_revealed)
        picks = np.asarray(strategy.propose(view, k, strat_rng), dtype=int)
        if len(picks) != k:
            raise ValueError(f"{strategy.name} proposed {len(picks)} genes, expected {k}")
        if record_predictions and getattr(strategy, "last_prediction", None) is not None:
            idx, mu, sd = strategy.last_prediction
            tr.predictions.append({"round": rnd, "idx": np.asarray(idx), "mu": np.asarray(mu), "sigma": np.asarray(sd),
                                   "y": camp.truth_values(idx), "picked": np.isin(idx, picks)})
        camp.reveal(picks)
        rnd += 1
        snapshot(rnd)
    tr.order_global = [int(pool_global[i]) for i in camp._revealed]
    return tr

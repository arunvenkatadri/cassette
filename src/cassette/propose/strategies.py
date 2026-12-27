"""The four strategies compared in the benchmark (plus variants that share their model).

A strategy sees a :class:`~cassette.propose.campaign.View` and returns the indices (into ``view.pair_genes``)
of ``k`` untested pairs. It must not hold or look for anything else.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm

from .campaign import View
from .features import build_features, select_features
from .models import MODELS


def _top_k(score: np.ndarray, candidates: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """Highest ``k`` scores among candidates; ties broken at random."""
    jitter = rng.random(len(candidates)) * 1e-12
    order = np.argsort(-(score + jitter), kind="stable")
    return candidates[order[:k]]


class RandomStrategy:
    name = "random"
    last_prediction = None

    def propose(self, view: View, k: int, rng: np.random.Generator) -> np.ndarray:
        return rng.choice(view.candidate_idx, size=k, replace=False)


class TopSinglesStrategy:
    """"Top hits from last time": pairs whose two single-gene profiles had the largest effects."""

    name = "top_singles"
    last_prediction = None

    def propose(self, view: View, k: int, rng: np.random.Generator) -> np.ndarray:
        norms = np.linalg.norm(view.singles, axis=1)
        idx = view.single_index()
        score = np.array([norms[idx[a]] + norms[idx[b]] for a, b in view.pair_genes])
        cand = view.candidate_idx
        return _top_k(score[cand], cand, k, rng)


class ModelStrategy:
    """Fit a model on the revealed pairs, then rank candidates by an acquisition.

    acquisition: ``mean`` (exploit only), ``ucb`` (mean + kappa*sd) or ``ei`` (expected improvement over the
    best revealed value). ``last_prediction`` keeps (candidate idx, mean, sd) from the latest call so the
    harness can compare them with the truth afterwards.
    """

    def __init__(self, model: str = "gp", acquisition: str = "mean", kappa: float = 1.0, name: str | None = None,
                 features: str = "full"):
        if acquisition not in {"mean", "ucb", "ei"}:
            raise ValueError(acquisition)
        self.model, self.acquisition, self.kappa, self.features = model, acquisition, kappa, features
        self.name = name or f"{model}_{acquisition}" + (f"{kappa:g}" if acquisition == "ucb" else "")
        self.last_prediction = None

    def propose(self, view: View, k: int, rng: np.random.Generator) -> np.ndarray:
        X = select_features(build_features(view), self.features)
        rev, cand = view.revealed_idx, view.candidate_idx
        y = view.revealed_values()
        m = MODELS[self.model](seed=int(rng.integers(2**31 - 1))).fit(X[rev], y, X_scale=X)
        mu, sd = m.predict(X[cand])
        self.last_prediction = (cand.copy(), mu.copy(), sd.copy())
        if self.acquisition == "mean":
            score = mu
        elif self.acquisition == "ucb":
            score = mu + self.kappa * sd
        else:
            best = y.max()
            z = (mu - best) / sd
            score = (mu - best) * norm.cdf(z) + sd * norm.pdf(z)
        return _top_k(score, cand, k, rng)


def default_strategies() -> list:
    """Pre-declared set. 3 and 4 share one model (GP) so the only difference is the acquisition."""
    return [
        RandomStrategy(),
        TopSinglesStrategy(),
        ModelStrategy("gp", "mean", name="model_exploit"),
        ModelStrategy("gp", "ucb", kappa=1.0, name="model_ucb"),
    ]


def variant_strategies() -> list:
    return [
        ModelStrategy("gp", "ei", name="gp_ei"),
        ModelStrategy("gp", "ucb", kappa=2.0, name="gp_ucb2"),
        ModelStrategy("rf", "mean", name="rf_exploit"),
        ModelStrategy("rf", "ucb", kappa=1.0, name="rf_ucb"),
        ModelStrategy("ridge", "mean", name="ridge_exploit"),
    ]

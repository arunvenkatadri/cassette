"""Strategies for choosing which gene to perturb next. Each sees only a :class:`GeneView`."""

from __future__ import annotations

import numpy as np
from scipy.stats import norm

from .gene_campaign import GeneView
from .gene_features import control_features
from .gene_models import ProfileGP
from .models import MODELS
from .strategies import _top_k


class GeneRandom:
    name = "random"
    last_prediction = None

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        return rng.choice(view.candidate_idx, size=k, replace=False)


class ExprHigh:
    """Heuristic: genes most highly expressed in control cells first (genes absent from the matrix last)."""

    name = "expr_high"
    last_prediction = None

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        cand = view.candidate_idx
        t = view.target_idx[cand]
        score = np.where(t >= 0, view.pub.ctrl_mean[np.where(t >= 0, t, 0)], -np.inf)
        return _top_k(score, cand, k, rng)


class CoexprNeighbours:
    """Heuristic: genes whose control co-expression neighbours among the tested genes were hits so far.

    "Hit so far" = revealed gene in the top quartile of revealed objective values. Score = share of the
    ``n_neighbours`` most co-expressed tested genes (cosine in the control co-expression embedding) that are hits,
    ties broken by mean similarity to all hits so far.
    """

    name = "coexpr_neighbours"
    last_prediction = None

    def __init__(self, n_neighbours: int = 5):
        self.n_neighbours = n_neighbours

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        cand, rev = view.candidate_idx, view.revealed_idx
        E = control_features(view.pub, view.target_idx)[:, 4:]
        E = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9)
        vals = view.revealed_values()
        hit = vals >= np.quantile(vals, 0.75)
        sim = E[cand] @ E[rev].T
        nn = min(self.n_neighbours, len(rev))
        top = np.argpartition(-sim, nn - 1, axis=1)[:, :nn]
        frac = hit[top].mean(1)
        mean_hit_sim = sim[:, hit].mean(1) if hit.any() else np.zeros(len(cand))
        return _top_k(frac + 1e-3 * mean_hit_sim, cand, k, rng)


class KCenter:
    """Model-free diversity: greedy farthest-point sampling in the standardised control-feature space."""

    name = "kcenter"
    last_prediction = None

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        F = control_features(view.pub, view.target_idx)
        F = (F - F.mean(0)) / (F.std(0) + 1e-9)
        cand, rev = view.candidate_idx, view.revealed_idx
        d = np.min(((F[cand][:, None, :] - F[rev][None, :, :]) ** 2).sum(2), axis=1) if len(rev) else np.full(len(cand), np.inf)
        picks = []
        for _ in range(k):
            j = int(np.argmax(d + rng.random(len(d)) * 1e-9))
            picks.append(cand[j])
            d = np.minimum(d, ((F[cand] - F[cand[j]]) ** 2).sum(1))
            d[j] = -1.0
        return np.array(picks)


class GPMagnitude:
    """Scalar model of the objective with an acquisition: ``mean`` (exploit), ``ucb`` or ``ei``."""

    def __init__(self, model: str = "gp", acquisition: str = "mean", kappa: float = 1.0, name: str | None = None,
                 use_response: bool = True):
        self.model, self.acquisition, self.kappa, self.use_response = model, acquisition, kappa, use_response
        self.name = name or f"{model}_{acquisition}"
        self.last_prediction = None

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        X = view.features(view.target_idx, use_response=self.use_response)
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
            z = (mu - y.max()) / sd
            score = (mu - y.max()) * norm.cdf(z) + sd * norm.pdf(z)
        return _top_k(score, cand, k, rng)


class GPUncertainty:
    """Pure-uncertainty acquisition for the profile model: the candidates the profile GP is least sure about."""

    name = "gp_uncertainty"
    last_prediction = None

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        X = view.features(view.target_idx)
        rev, cand = view.revealed_idx, view.candidate_idx
        m = ProfileGP(seed=int(rng.integers(2**31 - 1))).fit(X[rev], view.revealed_profiles(), X_scale=X)
        _, sd = m.predict(X[cand])
        return _top_k(sd, cand, k, rng)


def default_gene_strategies() -> list:
    return [GeneRandom(), ExprHigh(), CoexprNeighbours(), KCenter(),
            GPMagnitude("gp", "mean", name="gp_exploit"), GPMagnitude("gp", "ucb", kappa=1.0, name="gp_ucb"),
            GPUncertainty()]


def gene_variant_strategies() -> list:
    return [GPMagnitude("gp", "ucb", kappa=2.0, name="gp_ucb2"), GPMagnitude("gp", "ei", name="gp_ei"),
            GPMagnitude("rf", "mean", name="rf_exploit"), GPMagnitude("rf", "ucb", name="rf_ucb"),
            GPMagnitude("gp", "mean", name="gp_exploit_ctrl_only", use_response=False)]

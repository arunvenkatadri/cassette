"""Strategies that use public prior knowledge (see :mod:`cassette.propose.knowledge`).

Two families, so that a knowledge-using model is compared with knowledge-using rules and not only with
knowledge-free ones:

* ``KBRule`` / ``KBComposite``: **no model, no learning from the screen**. Rank genes by a public score (most essential
  in DepMap first, members of large complexes first, highest STRING degree first, or a fixed average of ranks).
* ``GPKnowledge`` / ``GPKnowledgeUncertainty`` / ``KBKCenter``: the same Gaussian-process machinery as the knowledge-free
  strategies, on features = control-cell features + revealed-profile features + knowledge blocks, each switchable.

All of them see only a :class:`~cassette.propose.gene_campaign.GeneView`; the knowledge base inside it is gene-level.
"""

from __future__ import annotations

import numpy as np
from scipy import stats
from scipy.stats import norm

from .gene_campaign import GeneView
from .gene_models import ProfileGP
from .knowledge import CLEAN_DEPMAP, SOURCES
from .models import MODELS
from .strategies import _top_k

CLEAN_SOURCES = ("go", "complex", "string", "reactome", "depmap", "genept")   # "depmap" = K562 and myeloid lines removed
DEPMAP_ALL_SOURCES = ("go", "complex", "string", "reactome", "depmap_all", "genept")


def _need_kb(view: GeneView):
    if view.kb is None:
        raise ValueError("this strategy needs a knowledge base: pass kb=... when running the campaign")
    return view.kb


class KBRule:
    """Model-free rule: highest (``direction=+1``) or lowest (``-1``) value of one public scalar first; unknown genes last."""

    last_prediction = None

    def __init__(self, name: str, key: str, direction: int):
        self.name, self.key, self.direction = name, key, direction

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        kb = _need_kb(view)
        cand = view.candidate_idx
        v = kb.scalar(self.key, [view.genes[i] for i in cand]) * self.direction
        return _top_k(np.where(np.isnan(v), -np.inf, v), cand, k, rng)


class KBComposite:
    """Model-free: mean of percentile ranks (over the whole candidate pool, which is public) of several scores.

    ``parts`` are ``(scalar key, direction)`` pairs; the extra part ``("expr", +1)`` is control-cell expression.
    Unknown genes get rank 0 for that part.
    """

    last_prediction = None

    def __init__(self, name: str, parts: list[tuple[str, int]]):
        self.name, self.parts = name, parts

    def _pct(self, v: np.ndarray) -> np.ndarray:
        ok = ~np.isnan(v)
        out = np.zeros(len(v))
        if ok.any():
            out[ok] = (stats.rankdata(v[ok]) - 0.5) / ok.sum()
        return out

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        kb = _need_kb(view)
        names = list(view.genes)
        score = np.zeros(len(names))
        for key, d in self.parts:
            if key == "expr":
                t = view.target_idx
                v = np.where(t >= 0, view.pub.ctrl_mean[np.where(t >= 0, t, 0)], np.nan)
            else:
                v = kb.scalar(key, names)
            score += self._pct(v * d)
        cand = view.candidate_idx
        return _top_k(score[cand] / len(self.parts), cand, k, rng)


class GPKnowledge:
    """Scalar GP/RF on the log noise-corrected magnitude with switchable feature blocks and an acquisition."""

    def __init__(self, name: str, *, sources=CLEAN_SOURCES, use_control: bool = True, use_response: bool = True,
                 acquisition: str = "mean", kappa: float = 1.0, model: str = "gp"):
        self.name, self.sources, self.use_control, self.use_response = name, tuple(sources), use_control, use_response
        self.acquisition, self.kappa, self.model = acquisition, kappa, model
        self.last_prediction = None

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        _need_kb(view) if self.sources else None
        X = view.features_with(view.target_idx, view.genes, use_control=self.use_control, use_response=self.use_response,
                               sources=self.sources)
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
            raise ValueError(self.acquisition)
        return _top_k(score, cand, k, rng)


class GPKnowledgeUncertainty:
    """Objective B acquisition: candidates the profile GP (with knowledge features) is least sure about."""

    last_prediction = None

    def __init__(self, name: str = "gpk_uncertainty", sources=CLEAN_SOURCES):
        self.name, self.sources = name, tuple(sources)

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        X = view.features_with(view.target_idx, view.genes, sources=self.sources)
        rev, cand = view.revealed_idx, view.candidate_idx
        m = ProfileGP(seed=int(rng.integers(2**31 - 1))).fit(X[rev], view.revealed_profiles(), X_scale=X)
        _, sd = m.predict(X[cand])
        return _top_k(sd, cand, k, rng)


class KBKCenter:
    """Model-free diversity in the space of control-cell + knowledge features (the knowledge analogue of ``kcenter``)."""

    last_prediction = None

    def __init__(self, name: str = "kb_kcenter", sources=CLEAN_SOURCES):
        self.name, self.sources = name, tuple(sources)

    def propose(self, view: GeneView, k: int, rng: np.random.Generator) -> np.ndarray:
        F = view.features_with(view.target_idx, view.genes, use_response=False, sources=self.sources)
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


# ---- the strategy sets of the knowledge benchmark ---------------------------------------------------------
def knowledge_rules() -> list:
    """Knowledge-only heuristics (no model, no learning from the screen)."""
    return [
        KBRule("h_depmap_nomyeloid", f"depmap_{CLEAN_DEPMAP}_mean", -1),      # most essential first; K562 + all myeloid lines removed
        KBRule("h_depmap_nok562", "depmap_nok562_mean", -1),
        KBRule("h_depmap_all", "depmap_all_mean", -1),
        KBRule("h_depmap_k562_only", "depmap_k562_only", -1),                  # circular reference: K562's own CRISPR fitness score
        KBRule("h_complex", "complex_max_size", +1),                          # members of the largest complexes first
        KBRule("h_string", "string_degree", +1),                              # most-connected genes first
        KBComposite("h_composite", [(f"depmap_{CLEAN_DEPMAP}_mean", -1), ("complex_max_size", +1), ("string_degree", +1)]),
        KBComposite("h_composite_expr", [(f"depmap_{CLEAN_DEPMAP}_mean", -1), ("complex_max_size", +1), ("string_degree", +1),
                                         ("expr", +1)]),
    ]


def knowledge_models() -> list:
    """Headline models: exploit and UCB with all knowledge blocks (clean DepMap) + control + revealed-profile features."""
    return [GPKnowledge("gpk_exploit"), GPKnowledge("gpk_ucb", acquisition="ucb", kappa=1.0)]


def knowledge_ablations() -> list:
    """Exploit-only variants for the ablation: DepMap variant, response/control features off, one source at a time, leave one out."""
    out = [GPKnowledge("gpk_exploit_depmap_all", sources=DEPMAP_ALL_SOURCES),
           GPKnowledge("gpk_noresp", use_response=False),                       # control + knowledge only (no learning from revealed profiles)
           GPKnowledge("gpk_only", use_control=False, use_response=False)]      # knowledge features only
    for s in CLEAN_SOURCES:
        out.append(GPKnowledge(f"gpk_with_{s}", sources=(s,)))                  # control + response + this source alone
    for s in CLEAN_SOURCES:
        out.append(GPKnowledge(f"gpk_without_{s}", sources=tuple(x for x in CLEAN_SOURCES if x != s)))
    return out


def knowledge_objective_b() -> list:
    return [GPKnowledgeUncertainty(), KBKCenter()]

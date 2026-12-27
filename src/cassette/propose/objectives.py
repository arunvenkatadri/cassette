"""What counts as a "valuable" experiment. Fixed before any benchmark run.

Primary (``interaction``): genetic-interaction strength. For a pair (A, B) with delta profiles
(perturbed pseudobulk minus control pseudobulk) ``d_A``, ``d_B`` and ``d_AB``::

    interaction(A, B) = || d_AB - (d_A + d_B) ||_2        # deviation from the additive expectation

Sensitivity (``magnitude``): overall effect magnitude of the pair, ``|| d_AB ||_2``.

In both cases a pair is a *hit* when its value is in the top quartile of all pairs in the pool
(value >= the 75th percentile). The threshold is a property of the dataset, used only to score the
campaign; strategies never see it.
"""

from __future__ import annotations

import numpy as np

from .data import PairScreen

DEFINITIONS = {
    "interaction": "L2 norm of (pair delta profile - (delta_A + delta_B)); hit = top quartile of the pool",
    "magnitude": "L2 norm of the pair delta profile; hit = top quartile of the pool",
}
HIT_QUANTILE = 0.75


def interaction_strength(pair: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise ``||pair - (a + b)||_2``; all arguments are (n, n_panel)."""
    return np.linalg.norm(np.atleast_2d(pair) - np.atleast_2d(a) - np.atleast_2d(b), axis=1)


def effect_magnitude(pair: np.ndarray, a: np.ndarray | None = None, b: np.ndarray | None = None) -> np.ndarray:
    return np.linalg.norm(np.atleast_2d(pair), axis=1)


OBJECTIVES = {"interaction": interaction_strength, "magnitude": effect_magnitude}


def single_profiles_for(screen_singles: np.ndarray, index: dict[str, int], pairs: list[tuple[str, str]]):
    a = np.vstack([screen_singles[index[g]] for g, _ in pairs])
    b = np.vstack([screen_singles[index[g]] for _, g in pairs])
    return a, b


def objective_values(screen: PairScreen, name: str) -> np.ndarray:
    """Objective for every pair in the pool (evaluation-side; uses the hidden pair profiles)."""
    a, b = single_profiles_for(screen.singles, screen.single_index(), screen.pair_genes)
    return OBJECTIVES[name](screen.pairs, a, b)


def hit_mask(values: np.ndarray, quantile: float = HIT_QUANTILE) -> np.ndarray:
    return values >= np.quantile(values, quantile)

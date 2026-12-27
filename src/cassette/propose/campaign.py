"""The simulated discovery loop and the information barrier around it.

A :class:`Campaign` owns the hidden truth (every pair's measured profile). A strategy only ever receives a
:class:`View`, which holds the single-gene profiles, the *names* of all pairs in the pool, and the profiles
of pairs revealed so far. Unrevealed profiles never leave the Campaign until ``reveal`` is called.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .data import PairScreen
from .objectives import OBJECTIVES, hit_mask, objective_values, single_profiles_for


@dataclass(frozen=True)
class View:
    """Everything a strategy may use at one point in a campaign."""

    objective: str
    panel: tuple[str, ...]
    single_genes: tuple[str, ...]
    singles: np.ndarray                      # (n_singles, n_panel)
    pair_genes: tuple[tuple[str, str], ...]  # all pairs in the pool: identities only
    revealed_idx: np.ndarray                 # indices into pair_genes, in order of reveal
    revealed_profiles: np.ndarray            # (n_revealed, n_panel)

    @property
    def n_pool(self) -> int:
        return len(self.pair_genes)

    @property
    def candidate_idx(self) -> np.ndarray:
        mask = np.ones(self.n_pool, dtype=bool)
        mask[self.revealed_idx] = False
        return np.flatnonzero(mask)

    def single_index(self) -> dict[str, int]:
        return {g: i for i, g in enumerate(self.single_genes)}

    def revealed_values(self) -> np.ndarray:
        """Objective value of every revealed pair, computed from what has been measured."""
        pairs = [self.pair_genes[i] for i in self.revealed_idx]
        if not pairs:
            return np.zeros(0)
        a, b = single_profiles_for(self.singles, self.single_index(), pairs)
        return OBJECTIVES[self.objective](self.revealed_profiles, a, b)


class Campaign:
    """Hidden truth plus the reveal log. Strategies get views, never this object."""

    def __init__(self, screen: PairScreen, objective: str, seed_idx: np.ndarray):
        self.objective = objective
        self._screen_meta = (screen.panel, screen.single_genes, screen.singles, screen.pair_genes)
        self._truth = np.array(screen.pairs, copy=True)           # hidden
        self._values = objective_values(screen, objective)        # hidden (evaluation only)
        self._hits = hit_mask(self._values)                       # hidden (evaluation only)
        self._revealed: list[int] = []
        self.reveal(np.asarray(seed_idx, dtype=int))

    @property
    def n_pool(self) -> int:
        return len(self._screen_meta[3])

    @property
    def n_revealed(self) -> int:
        return len(self._revealed)

    @property
    def n_hits(self) -> int:
        return int(self._hits.sum())

    def hits_found(self) -> int:
        return int(self._hits[self._revealed].sum())

    def reveal(self, idx: np.ndarray) -> None:
        idx = np.asarray(idx, dtype=int)
        if len(set(idx.tolist())) != len(idx):
            raise ValueError("duplicate pairs in one proposal")
        dup = set(idx.tolist()) & set(self._revealed)
        if dup:
            raise ValueError(f"pairs already tested: {sorted(dup)}")
        if idx.size and (idx.min() < 0 or idx.max() >= self.n_pool):
            raise ValueError("proposal contains pairs outside the pool")
        self._revealed.extend(int(i) for i in idx)

    def view(self) -> View:
        panel, genes, singles, pair_genes = self._screen_meta
        rev = np.array(self._revealed, dtype=int)
        return View(
            objective=self.objective,
            panel=tuple(panel),
            single_genes=tuple(genes),
            singles=singles.copy(),
            pair_genes=tuple(pair_genes),
            revealed_idx=rev.copy(),
            revealed_profiles=self._truth[rev].copy(),
        )

    # ---- evaluation-side helpers (the harness, not strategies, may call these) ----------------------
    def truth_values(self, idx: np.ndarray) -> np.ndarray:
        return self._values[np.asarray(idx, dtype=int)]

    def scrambled_copy(self, rng: np.random.Generator) -> "Campaign":
        """Same revealed state, garbage in every unrevealed row. Used by the leakage test."""
        clone = object.__new__(Campaign)
        clone.objective = self.objective
        clone._screen_meta = self._screen_meta
        clone._revealed = list(self._revealed)
        clone._truth = self._truth.copy()
        hidden = np.setdiff1d(np.arange(self.n_pool), self._revealed)
        clone._truth[hidden] = rng.normal(scale=100.0, size=clone._truth[hidden].shape)
        clone._values = self._values.copy()
        clone._values[hidden] = rng.normal(scale=100.0, size=hidden.size)
        clone._hits = self._hits.copy()
        clone._hits[hidden] = rng.random(hidden.size) < 0.5
        return clone


@dataclass
class Trace:
    """What one campaign produced."""

    strategy: str
    objective: str
    seed: int
    n_seed: int
    batch_size: int
    n_hits_total: int
    experiments: list[int] = field(default_factory=list)      # experiments run after each round (incl. seeds)
    hits: list[int] = field(default_factory=list)             # hits found after each round
    order: list[int] = field(default_factory=list)            # pair indices in reveal order
    predictions: list[dict] = field(default_factory=list)     # per round: candidate idx, mu, sigma, truth


def run_campaign(screen: PairScreen, strategy, objective: str, seed: int, *, n_seed: int = 10, batch_size: int = 5,
                 record_predictions: bool = False, max_rounds: int | None = None) -> Trace:
    """Run one strategy to pool exhaustion. ``seed`` fixes the seed set and the strategy's randomness."""
    seed_rng = np.random.default_rng([seed, 0])      # same seed set for every strategy at a given seed
    strat_rng = np.random.default_rng([seed, 1])
    seed_idx = seed_rng.choice(screen.n_pairs, size=n_seed, replace=False)
    camp = Campaign(screen, objective, seed_idx)
    trace = Trace(strategy.name, objective, seed, n_seed, batch_size, camp.n_hits)
    trace.experiments.append(camp.n_revealed)
    trace.hits.append(camp.hits_found())
    rounds = 0
    while camp.n_revealed < camp.n_pool and (max_rounds is None or rounds < max_rounds):
        view = camp.view()
        k = min(batch_size, camp.n_pool - camp.n_revealed)
        picks = np.asarray(strategy.propose(view, k, strat_rng), dtype=int)
        if len(picks) != k:
            raise ValueError(f"{strategy.name} proposed {len(picks)} pairs, expected {k}")
        if record_predictions and getattr(strategy, "last_prediction", None) is not None:
            idx, mu, sigma = strategy.last_prediction
            trace.predictions.append({"round": rounds, "idx": np.asarray(idx), "mu": np.asarray(mu),
                                      "sigma": np.asarray(sigma), "y": camp.truth_values(idx),
                                      "picked": np.isin(idx, picks)})
        camp.reveal(picks)
        rounds += 1
        trace.experiments.append(camp.n_revealed)
        trace.hits.append(camp.hits_found())
    trace.order = list(camp._revealed)
    return trace

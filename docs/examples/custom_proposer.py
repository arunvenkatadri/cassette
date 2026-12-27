"""Worked example: plug a proposer into the replay harness.

Two ways to write one. A class with ``name`` and ``propose(view, k, rng)``; or a plain function wrapped by ``as_proposer``.
Both see only the *view*: control-cell data for every candidate gene, and the profiles of the genes tested so far.

    uv run python docs/examples/custom_proposer.py            # replays the built-in Replogle screen (needs data/raw)
"""

from __future__ import annotations

import numpy as np
from sklearn.linear_model import RidgeCV

from cassette.propose.harness import as_proposer


class RidgeOnControls:
    """Learn which control-cell features go with a strong effect, from the genes tested so far, and test the top ones next."""

    name = "ridge_on_controls"
    last_prediction = None          # optional: set to (candidate_idx, mean, sd) to get a calibration table

    def propose(self, view, k, rng):
        X = view.features(view.target_idx, use_response=False)            # control-cell features of every pool gene
        X = (X - X.mean(0)) / (X.std(0) + 1e-9)
        tested, candidates = view.revealed_idx, view.candidate_idx        # indices into view.genes
        y = view.revealed_values()                                        # log noise-corrected effect of the tested genes
        model = RidgeCV(alphas=np.logspace(-2, 3, 12)).fit(X[tested], y)
        score = model.predict(X[candidates]) + 1e-9 * rng.random(len(candidates))   # rng: break ties reproducibly
        return candidates[np.argsort(-score)[:k]]


def most_expressed_first(view, k, rng):
    """No model at all: genes expressed highest in control cells first (unmeasured genes last)."""
    cand = view.candidate_idx
    t = view.target_idx[cand]
    score = np.where(t >= 0, view.pub.ctrl_mean[np.where(t >= 0, t, 0)], -np.inf)
    return cand[np.argsort(-score, kind="stable")[:k]]


EXPRESSED_FIRST = as_proposer(most_expressed_first, "expressed_first")


if __name__ == "__main__":
    from cassette.propose.harness import evaluate
    from cassette.propose.singles import load_replogle

    report = evaluate(load_replogle(), [RidgeOnControls(), EXPRESSED_FIRST], seeds=5, out_dir="results/example_ridge")
    print(report.to_markdown())

# Replay your own experiment proposer

`cassette.propose.harness` lets you test an experiment-selection method against history. You write one class (or
function) that sees only what a lab would know before running the next batch and returns the next batch; the harness
replays a finished screen, hides the results of every experiment you have not "run", reveals the ones you pick, and scores
the whole sequence against the truth. You get the tables, paired intervals, plot and leakage check that Cassette's own
strategies get (the two benchmarks reported in [`proposer-findings.md`](proposer-findings.md)).

## Try it in a minute, without downloading anything

The published benchmarks need a 1.5 GB screen. To see the harness work first, generate a tiny synthetic screen (a Cassette design plus an h5ad
of raw counts) and replay it with the worked example below:

```bash
python docs/examples/make_demo_screen.py demo
cassette propose replay --design demo/demo.design.csv --h5ad demo/demo.h5ad \
    --proposer docs/examples/custom_proposer.py:RidgeOnControls --seeds 3 --workers 1 -o demo/replay
```

It takes well under a minute and writes `demo/replay/replay_report.md` and `replay.png`. The data are random numbers with a made-up
effect structure and only 60 perturbations, so the report is marked "non-standard protocol" and **says nothing about biology or about
how good any proposer is**; it only shows that the loop, the leakage check and the tables run on your machine.

## The interface

```python
class MyProposer:
    name = "my_proposer"                    # unique label in the tables
    last_prediction = None                  # optional: (candidate_idx, mean, sd) -> calibration table

    def propose(self, view, k, rng):
        ...                                  # return k distinct indices of *untested* candidates
```

A function `f(view, k, rng)` works too: `from cassette.propose.harness import as_proposer; p = as_proposer(f, "name")`.
`rng` is a `numpy.random.Generator` the harness seeds; use it for every random choice so runs are reproducible.

### What `view` contains (single-gene screens, `GeneView`)

| attribute | meaning |
|---|---|
| `view.genes` | names of the candidate pool (the held-out evaluation genes are not listed) |
| `view.target_idx` | column of each gene in the control-cell tables, `-1` if the gene is not measured |
| `view.pub` | control-cell data only: `ctrl_mean`, `ctrl_sd`, `ctrl_det`, `ctrl_embedding`, `genes_all`, `panel_idx` |
| `view.revealed_idx` | indices (into `view.genes`) of the genes tested so far, in order |
| `view.revealed_deltas`, `view.revealed_n_cells` | their effect profiles and cell counts: the **only** outcome data you get |
| `view.candidate_idx` | indices still untested: pick from these |
| `view.revealed_values()` | the replay objective for tested genes: log of the noise-corrected effect magnitude |
| `view.features(view.target_idx, use_response=...)` | the built-in control-cell (and revealed-profile) features, ready for a model |
| `view.kb` | optional public gene-knowledge base (`evaluate(..., kb=...)`), looked up by gene name; `None` otherwise |

For a pair screen (`PairScreen`, e.g. Norman 2019) the view is `cassette.propose.campaign.View`: the single-gene
profiles, the names of every candidate pair and the revealed pair profiles.

### Run it

```python
from cassette.propose.harness import evaluate
from cassette.propose.singles import load_replogle        # or screen_from_design(...), below

report = evaluate(load_replogle(), [MyProposer()], seeds=30, out_dir="results/mine", workers=8)
print(report.to_markdown())
```

`evaluate` runs the leakage check first (and raises `LeakageError` if it fails; `strict=False` reports instead), then
`seeds` campaigns per strategy, and writes to `out_dir`: `replay_report.md`, `replay_summary.csv` (AUC, hits found and
enrichment at each budget with 95% intervals), `replay_paired_differences.csv` (your proposer minus each baseline, per seed),
`replay_gap_closed.csv` (share of the random-to-oracle gap closed), `replay_calibration.csv` (if you expose
`last_prediction`), `replay_runs.csv` (every run), `replay_leakage.json` and `replay.png`. The default baselines are random,
"highest control expression first" and a knowledge-free Gaussian process; pass `baselines=[...]` for your own, or
`kb=` to add the knowledge-using rules and model. `untested_error=True` also scores how well a profile model trained on
your revealed genes predicts held-out genes (slower).

Proposers run in worker processes, so a class must be importable (in a module, not in a notebook or a `__main__`
script, and not a lambda). Otherwise the harness falls back to one process and says so in the report notes.

### The worked example

`docs/examples/custom_proposer.py` (executed by `tests/test_harness.py`):

```python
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
```

## The leakage check, and what it does not cover

`check_no_leakage(proposer, screen)` runs the proposer on the real campaign and on a copy in which every unrevealed and
held-out profile, value and cell count is garbage, with the same random numbers, for three rounds. Proposals (and
`last_prediction`) must be identical. The test suite shows it fails a proposer that reads the hidden truth.

It **cannot** catch a proposer that opens the screen's files itself, keeps module-level state between runs, or relies on a
knowledge source built from the screen; the harness does not sandbox your code. For knowledge sources, run
`knowledge_diagnostics` (how strongly each score tracks the screen's own outcome) and read the source's provenance.

## Your own screen: a Cassette design plus an h5ad

```bash
uv run cassette propose replay --design my_screen.design.csv --h5ad my_screen.h5ad \
    --proposer my_methods.py:MyProposer --seeds 10 -o results/my_screen
```

or in Python:

```python
from cassette.propose.custom import screen_from_design
screen, resolution = screen_from_design("my_screen.h5ad", "my_screen.design.csv")
print(resolution)      # which obs columns were used, how many perturbations matched
```

What it does: reads the perturbation column, control label and batch column from the design (and the
`my_screen.fields.json` sidecar that records which `obs` column each field was read from; otherwise it picks the obs column
whose values match the design's targets), refuses to continue if the two files look like different screens or the counts
are not raw counts, then normalises (CP10K + log1p), takes a 2,000-gene panel from control cells, forms batch-matched
pseudobulk profiles and a noise-corrected effect size per perturbation, and replays. Perturbations with fewer than 20 cells
are dropped.

Limits, stated plainly:

* **Single-gene perturbations only.** A design with several targets per vector is refused; replay combinations with a pair
  table (`cassette propose prepare`).
* **The objective is fixed:** effect magnitude after noise correction, hit = top decile. A different objective (a
  phenotype score, a pathway readout) needs a code change in `gene_benchmark.py`; it is not a parameter.
* **Defaults scale to the screen but are untuned.** Below about 1,500 perturbations the harness uses a smaller seed set
  and budget (reported as "non-standard protocol"); with a few hundred perturbations the intervals are wide and the held-out
  pool is tiny. A result on your screen says how a proposer would have done *on that screen*, which is one pool, chosen by
  whoever built the screen (see the pool-selection caveat in `results/propose/README.md`).
* The h5ad must hold raw counts (dense or CSR) in `X`. Controls must have at least 100 cells.
* Memory: control cells are held densely (cells x genes in float32); a 20,000-gene screen with 20,000 control cells needs
  about 2 GB.

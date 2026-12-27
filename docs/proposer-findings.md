# What the proposer benchmarks found

Plain summary of three retrospective tests of "can a model choose the next perturbations better than cheap rules?". All replay a
finished screen: the proposer sees only what a real experimenter would have (control cells and the results already revealed), picks the next
batch, and is scored against the hidden outcomes. Every result is a mean over seeds with 95% intervals; "paired" differences compare strategies on the same seeds.
Full tables, protocols and caveats: [results/propose/README.md](../results/propose/README.md). Interface for your own proposer: [proposer-harness.md](proposer-harness.md).

## 1. Norman 2019 (pairs of genes, K562 CRISPRa)

Question: can a model pick which gene *pairs* to test next (find strong or non-additive interactions)?
**Found:** the model was not faster than the best simple baseline (greedy on the already-measured single-gene effects), and the uncertainty-aware
variant (GP + UCB) was no better than plain exploitation. Caveat: 131 hand-picked pairs, a pool already filtered towards interesting ones.

## 2. Replogle 2022 (single genes, K562, no outside knowledge)

Question: which gene should be perturbed next (find genes with large transcriptional effects), using only control cells and revealed profiles?
**Found:** a Gaussian-process model found hits somewhat faster than the best cheap heuristic (+0.011 AUC, +4 points of hits at 500 experiments), unlike
on Norman, but the gain was small: 1.4x enrichment over random at 500 experiments, against 3.2x for an oracle that knows the answer. Uncertainty-guided
picking added nothing. For *predicting the profiles of untested genes*, no acquisition (uncertainty, diversity) beat random selection.

## 3. Replogle 2022 with public prior knowledge (same protocol)

Question: does public biology (GO, protein complexes, STRING, Reactome, DepMap, GenePT) close the gap, and does a model then beat cheap rules built on the same knowledge?

| | enrichment at 500 experiments | hits found at 500 | AUC (0 random-to-oracle 1) |
|---|---|---|---|
| random | 1.04x | 32% | 0.180 |
| best model without knowledge | 1.43x | 44% | 0.266 |
| cheap heuristic without knowledge (control expression) | 1.26x | 39% | 0.251 |
| best knowledge-only rule (no model) | 1.96x | 61% | 0.374 |
| model with knowledge | **2.34x** | **72%** | **0.430** |
| oracle | 3.23x | 100% | 0.830 |

* **Knowledge helps a lot:** it closes about 59% of the random-to-oracle gap in enrichment at 500 experiments (17% without it) and 39% of the gap in AUC (13% without it), on 30/30 seeds. Shuffling the knowledge across genes
  removes the whole gain, so it is the gene-specific information that matters.
* **DepMap (CRISPR essentiality across cell lines) carries most of it.** Removing K562 and all 41 other myeloid lines from DepMap changes nothing
  (the signal is general essentiality, not K562 data). No source was built from this screen or K562 Perturb-seq (audit in the README).
* **The model beats the best cheap rule, modestly:** +0.057 AUC (0.051 to 0.063), 30/30 seeds, +11.8 points of hits at 500. But a ridge regression
  on the same features recovers most of that (0.421 against 0.430), so the gain is from *fitting weights to the revealed outcomes*, not from the Gaussian process.
* **What did not help:** revealed-profile features (no change), uncertainty-guided acquisition (slightly worse), and for the
  "predict untested genes" objective every acquisition was no better than random. Knowledge features do make held-out prediction better (error 0.825 to 0.709), for any selection strategy.

## What this supports and what it does not

Supported, on this screen: a model fitted on the screen's own revealed outcomes, using public knowledge, narrows the candidate space better than equal-weight cheap rules
using the same knowledge, and much better than a knowledge-free model.
Not supported: that uncertainty-aware acquisition helps; that learning from revealed profiles helps; that the model's advantage is more than a regression's;
that any of this holds beyond one K562 essential-gene screen with an essentiality-friendly pool and a magnitude objective (untested elsewhere).
Negative results above are results, not failures to be fixed.

# Retrospective test of an experiment proposer: Norman 2019

**Question.** On historical data, does a model-guided proposer find the valuable experiments faster than simple
baselines? **Answer on this benchmark: not faster than the best simple baseline, and the uncertainty-aware
acquisition adds nothing over exploiting the same model.** Details, intervals and caveats below.

Reproduce: `uv run python scripts/fetch_public_screens.py norman2019 && uv run python scripts/run_propose_benchmark.py`
(about 2.5 minutes on 12 cores). Code: `src/cassette/propose/`. Figure: `benchmark_norman2019.png`.

## Setup (fixed before the reported run; see `PROTOCOL` in `benchmark.py`)

* Data: Norman et al. 2019, K562 CRISPRa (scPerturb `NormanWeissman2019_filtered.h5ad`). Cells with `good_coverage`;
  per-cell CP10K + log1p; pseudobulk delta = perturbation mean minus control mean over a 2,000-gene highly-variable
  panel chosen **from control and single-gene cells only**. 105 single genes, **131 gene pairs** (the pool).
* "Valuable" (primary): **interaction strength** = `||d_AB - (d_A + d_B)||_2`; hits = top quartile of the pool
  (33 of 131). Sensitivity: **effect magnitude** = `||d_AB||_2`; hits = top quartile (33 of 131).
* Loop: the proposer sees all single profiles and 10 random seed pairs; each round it proposes 5 untested pairs, their
  profiles are revealed, the model refits; repeated until the pool is exhausted. The same seed set is used by every
  strategy at a given seed. 30 seeds (0-29); intervals are 95% t-intervals over seeds.
* Strategies: (1) random; (2) greedy on single-gene effect size (sum of the two singles' profile norms); (3) GP,
  highest predicted value; (4) the same GP with UCB (`mean + 1.0*sd`). 3 and 4 differ only in the acquisition.
  GP = constant*RBF + constant*linear + white noise on standardised features, normalised target. Features: singles'
  effect sizes, cosine/distance between the singles, size of the additive expectation, a 6-d PCA embedding of the
  singles (symmetrised), and per-gene shrunk leave-one-out means of the interaction of already-revealed pairs.
* Secondary variants (same loop): GP+EI, GP+UCB(2), random forest (exploit and UCB), ridge (exploit).
* No leakage: strategies receive a `View` (singles, pair *names*, revealed pair profiles) and nothing else. Tests
  replace every unrevealed profile/value with garbage and assert proposals and predictions are unchanged, for every
  strategy and both objectives (`tests/test_propose.py`), and show that a cheating strategy would fail that check.
* Development used seeds >= 1000 only. On them I compared four feature sets (full, scalars only, singles-only, one
  feature) for the GP; none changed the picture (AUC 0.72-0.75 for all). The pre-declared full feature set was kept.

## Results (30 seeds, mean and 95% interval)

AUC = area under hits-found fraction vs experiments run (seed pairs included), normalised to the x-range;
1.0 would be every hit at once. "Experiments to 50% / 80%" = total experiments run (of 131) to hold that share of hits.

### Primary: interaction-strength hits

| strategy | AUC | experiments to 50% | experiments to 80% | hits found at 30 | at 50 |
|---|---|---|---|---|---|
| 1 random | 0.524 (0.506-0.542) | 69.7 (65.7-73.6) | 110.0 (107.2-112.8) | 22% | 38% |
| 2 top singles (greedy) | **0.750** (0.744-0.755) | 37.8 (36.7-39.0) | **57.5** (56.6-58.4) | 45% | 70% |
| 3 GP exploit | 0.732 (0.725-0.739) | 37.2 (35.5-38.8) | 72.3 (68.6-76.1) | 42% | 71% |
| 4 GP + UCB | 0.733 (0.726-0.740) | 37.8 (36.4-39.3) | 67.8 (65.1-70.6) | 42% | 69% |
| oracle (reference, not a strategy) | 0.880 (0.876-0.884) | 26.7 | 36.7 | 67% | 100% |

Paired per-seed differences in AUC (`paired_differences.csv`): strategy 4 minus random **+0.209 (0.191 to 0.226)**,
better in 30/30 seeds; strategy 4 minus strategy 2 **-0.017 (-0.022 to -0.012)**, better in only 2/30 seeds; strategy 4
minus strategy 3 +0.001 (-0.003 to +0.005). To reach 80% of hits, strategy 4 needs 10.3 more experiments than
strategy 2 (7.6 to 13.1) and saves 42.2 versus random (37.7 to 46.6). To reach 50%, strategy 4 and strategy 2 tie.

### Sensitivity: effect-magnitude hits

| strategy | AUC | experiments to 50% | experiments to 80% | hits found at 30 | at 50 |
|---|---|---|---|---|---|
| 1 random | 0.527 (0.512-0.542) | 68.5 (65.0-72.0) | 109.0 (106.6-111.4) | 23% | 37% |
| 2 top singles (greedy) | 0.761 (0.755-0.768) | 34.0 (32.9-35.1) | 60.8 (59.4-62.3) | 47% | 75% |
| 3 GP exploit | 0.783 (0.775-0.791) | 35.0 (33.4-36.6) | 58.2 (56.3-60.0) | 45% | 75% |
| 4 GP + UCB | **0.785** (0.778-0.792) | 35.2 (33.7-36.6) | 56.5 (54.9-58.1) | 46% | 76% |
| oracle (reference) | 0.882 (0.879-0.886) | 26.3 | 36.3 | 68% | 100% |

Strategy 4 minus strategy 2: +0.023 AUC (0.018 to 0.029), better in 27/30 seeds; strategy 4 minus strategy 3: +0.002
(-0.005 to +0.009). Here the model edges the greedy baseline by about 2 AUC points and 4 experiments to reach 80%.

Secondary variants (AUC, interaction / magnitude): GP+EI 0.684 / 0.736, GP+UCB(2) 0.732 / 0.780, RF exploit
0.740 / 0.766, RF+UCB 0.736 / 0.773, ridge exploit 0.718 / 0.766. No variant beats the greedy baseline on the
primary objective by more than noise (RF exploit is within 0.01 of it, below it).

### Is strategy 4's uncertainty calibrated? (`calibration.csv`, `calibration_reliability.csv`)

Predictions for every untested pair at every round, compared with the truth afterwards (interaction objective):

* 68% intervals cover 66% of outcomes; 95% intervals cover 88%; mean z^2 = 2.0 (calibrated = 1). Slightly
  over-confident, worse early (fewer than 35 pairs tested: 58% / 83%) than late (71% / 91%).
* The sd barely ranks the errors: Spearman(sd, |error|) = 0.12. In the reliability plot, RMS error rises only from
  0.50 to 0.74 while predicted sd goes from 0.27 to 0.69, so low-sd pairs are as wrong as high-sd ones.
* The mean is only moderately accurate: Spearman(prediction, truth) over untested pairs = 0.45 (0.65 on the batches
  actually picked). The random forest's sd is wider (coverage 88% / 98%) and equally uninformative about which
  errors are large (0.06).
* On the magnitude objective the sd is somewhat more informative (0.25) and equally over-confident (61% / 89%).

Because the sd tells the acquisition little, UCB reorders very few picks relative to exploit, which is why 3 and 4 are
indistinguishable.

## Verdict

* The model beats random by a wide margin (+0.21 AUC), but so does choosing the pairs whose singles had the largest
  effects. The thesis rests on strategy 4 beating the cheap baselines; here it does not.
* Primary objective: the greedy-singles baseline is **better** than the model with uncertainty (AUC +0.017 for greedy;
  it needs 10 fewer experiments to reach 80% of hits). Magnitude objective: the model is slightly better (+0.023 AUC).
* Uncertainty adds nothing: UCB(1) vs exploit is +0.001 (-0.003 to +0.005) on the primary and +0.002 on the
  sensitivity objective.
* Interaction strength is largely predictable from the singles: Spearman(interaction, sum of single effect sizes)
  = 0.69 across all 131 pairs, which probably explains why the one-line heuristic is hard to beat.

## Caveats

* **The pool is already enriched.** The original authors chose which 131 pairs to build, so the pool is not a random
  sample of the ~5,460 possible pairs of the 105 genes; it is probably richer in strong or interacting pairs than that
  space (I could not measure this, because the unbuilt pairs have no data). Random therefore starts from a better hit
  rate than it would in an unfiltered space, and "find hits faster" is tested where cheap heuristics may already work well. A proposer might do relatively better (or worse) over a truly unfiltered space.
* One dataset, 131 pairs, 33 hits. The intervals are over random seeds (seed set, tie-breaks, model restarts), not
  over datasets or over the choice of pool; they say nothing about how a different screen would behave.
* The interaction score is a deviation norm on noisy pseudobulk profiles. It correlates with fewer cells per pair
  (Spearman -0.23), i.e. part of the "interaction" is measurement noise, and it grows with the size of the singles
  by construction. Hits therefore partly reward large effects, which favours the greedy baseline. No noise
  correction or batch (gem group) correction was applied; multiplet cells were not removed.
* Batches are the top-5 by acquisition with no diversification; kappa=1 and the GP kernel were fixed up front and not
  tuned (a quick look at EI, kappa=2, RF and ridge is included above). Tuning on 130 labels would risk overfitting
  this one pool.
* Only 10 seed pairs and batch size 5 were tried. The model has little to learn from in the first rounds (calibration is
  worst there), which may understate what a larger seed set would allow.
* This benchmark is on pairs only. The single-gene question (Replogle 2022 K562 essential, which genes to perturb next) needs a
  different loop and metric and is the second benchmark below.

## Files

`summary.csv` (means and intervals per strategy and objective), `runs.csv` (every run), `paired_differences.csv`,
`hit_curves.csv`, `calibration.csv`, `calibration_reliability.csv`, `benchmark_norman2019.json` (protocol, definitions,
all tables), `benchmark_norman2019.png` (curves, AUC, calibration).

---

# Second benchmark: which gene to perturb next (Replogle 2022, K562 essential)

Norman's pool was 131 hand-picked pairs. This benchmark uses a larger, less pre-filtered pool: all 2,021 single-gene
CRISPRi knockdowns in the Replogle 2022 K562 essential screen that have at least 20 cells. **Result: a Gaussian-process
model finds hits somewhat faster than the best cheap heuristic (+0.011 AUC, +4 percentage points of hits at 500
experiments), unlike on Norman where the heuristic won. But the gain is small (1.4x enrichment over random; a clairvoyant
proposer gets 3.2x), the uncertainty adds nothing, and no acquisition, uncertainty-based or diversity-based, improves
prediction of held-out genes over random selection.**

Reproduce: `uv run python scripts/fetch_public_screens.py replogle2022_k562_essential && uv run python scripts/run_propose_genes_benchmark.py`
(about 2 minutes to build the table from the 1.5 GB file, about 25 minutes for the benchmark on 12 cores).
Code: `src/cassette/propose/{singles,gene_features,gene_models,gene_campaign,gene_strategies,gene_benchmark}.py`;
CLI: `cassette propose benchmark-genes`. Files: `genes_*.csv`, `benchmark_replogle2022.json`, `benchmark_replogle2022.png`.
The Norman results above are untouched.

## Setup (fixed before the reported run; `PROTOCOL_GENES` in `gene_benchmark.py`)

* Data: 310,385 cells, 48 gem groups, raw counts. Per-cell CP10K + log1p; pseudobulk delta = perturbation mean minus the
  **batch-matched** control mean (each cell vs the control mean of its own gem group); panel = 2,000 highly variable genes
  chosen **from control cells only**; the perturbed gene's own entry is set to zero so "effect" means downstream
  transcriptional change (knockdown is kept separately). 36 perturbations with < 20 cells are dropped.
* Pool and loop: 2,021 perturbations; per seed a random 20% (404) is held out (never proposable, never revealed) and
  the remaining 1,617 are candidates. Start from **50 random genes; each round propose 50 untested genes; stop at a
  budget of 500 experiments** (25% of the pool, 31% of the candidates). 30 seeds (0-29); same seed set and held-out split
  for every strategy at a given seed. Intervals are 95% t-intervals over seeds. Development used seeds 1000-1005 only,
  and I looked at one 6-seed run of the seven primary strategies, plus a ridge-versus-GP check of the profile model on one dev split, before freezing; nothing was tuned afterwards.
* Allowed information: control cells only (target gene's baseline mean/detection/sd in controls and a 20-d co-expression
  embedding from an SVD of control cells), plus the profiles revealed so far (how strongly the target gene's own expression
  moved across revealed perturbations, and loadings on the top components of the revealed response matrix). No external
  annotation, pretrained model or deep learning. 186 targets (9%) are not in the expression matrix; their control features
  are zero with a flag.
* **Objective A (hit finding).** Value = `sqrt(max(||profile||^2 - noise floor, 0))`, the effect magnitude with the expected
  pseudobulk noise removed (floor = sum of control variances over the panel x (1/n_cells + 1/n_control)). Hit = top decile
  (primary; about 163 of the candidates per seed) or top quartile of all 2,021 perturbations. Sensitivity: the raw norm
  `||profile||` (the Norman convention). I made the corrected value primary because of the confound described below.
  The model regresses on `log1p(value)`.
* **Objective B (predicting the untested).** After each round a fixed evaluator (a multi-output GP, constant*RBF +
  linear + white noise on PCA coefficients of the revealed profiles) is trained on the revealed genes, the same for every
  strategy, and scored on (i) the held-out genes (primary: the same 404 genes whatever the strategy chose) and (ii) the genes still
  untested. Error = sum of squared prediction errors / sum of squared truth, noise floor subtracted from both
  ("fraction of true signal energy not explained"; 1.0 = predict no effect).
* Strategies: 1 random; 2a control expression (highest baseline expression of the target first); 2b co-expression
  neighbours of hits (share of the 5 most co-expressed tested genes that are hits so far, hit = top quartile of revealed
  values); 2c diversity (k-center in control-feature space, model-free); 3 GP exploit (highest predicted log-magnitude);
  4 GP + UCB (mean + 1.0 sd, same GP as 3); 5 pure uncertainty (largest predictive sd of the profile GP).
  Variants: GP+UCB(2), GP+EI, RF exploit/UCB, GP exploit with control-only features.
* No leakage: strategies get a `GeneView` (control-cell data, candidate names, revealed profiles and cell counts). Tests
  put garbage in every unrevealed and held-out profile and cell count and assert that proposals, predictions and features
  do not change, for every strategy, and that a cheating strategy would fail the same check.

## Is effect magnitude confounded? Yes, with cell count; mildly with knockdown (`benchmark_replogle2022.json`, `diagnostics`)

* Cells per perturbation: median 123 (min 20, max 1,996). The expected noise floor is **45% of the raw squared magnitude
  for the median perturbation**. Raw magnitude correlates negatively with cell count (Spearman -0.25): perturbations with few
  cells look as if they have bigger effects because their pseudobulk is noisier. The noise-corrected magnitude has no such
  correlation (+0.02) and agrees with raw magnitude (Spearman 0.92; 94% of corrected-decile hits are raw-decile hits).
* Knockdown strength (drop of the target's own log expression) correlates with corrected magnitude at +0.23 (raw +0.22):
  stronger knockdown goes with larger downstream effect, a real but modest relation; knockdown is unrelated to cell
  count (+0.003). The corrected magnitude also correlates with the target's baseline expression (+0.19).
* Hits have a median 149 cells against 121 for non-hits (more cells, after correction). Scoring hits by the raw norm instead gives the same ranking of strategies (below; the strategies still optimise the corrected value).

## Results: hit finding (30 seeds, mean and 95% interval)

AUC = area under the fraction-of-available-hits-found curve between 50 and 500 experiments, normalised (random is about
0.18, not 0.5, because only a third of the pool is tested). Enrichment = hits found at 500 divided by what random would
find by chance. Neither random nor any heuristic or model reaches 50% of the hits within 500 experiments (the oracle does
at 150), so "experiments to 50% / 80%" are all censored at the budget (columns `to50`, `to80`, `reach50`, `reach80` in
`genes_hit_summary.csv`; a few seeds of the random-forest variants and of GP exploit reach 50% for the quartile definition).

Primary definition (top decile, noise-corrected):

| strategy | AUC | hits found at 100 / 200 / 500 experiments | enrichment at 500 |
|---|---|---|---|
| 1 random | 0.180 (0.171-0.189) | 7% / 13% / 32% | 1.04 |
| 2a control expression | 0.251 (0.247-0.256) | 13% / 21% / 39% | 1.26 |
| 2b co-expression neighbours | 0.225 (0.212-0.238) | 8% / 17% / 39% | 1.26 |
| 2c diversity (k-center) | 0.213 (0.207-0.218) | 7% / 15% / 38% | 1.24 |
| 3 GP exploit | **0.266** (0.260-0.273) | 11% / 22% / 44% | 1.43 |
| 4 GP + UCB | 0.262 (0.257-0.268) | 12% / 22% / 44% | 1.41 |
| 5 GP pure uncertainty | 0.224 (0.219-0.229) | 10% / 17% / 38% | 1.23 |
| oracle (reference) | 0.830 (0.827-0.833) | 34% / 96% / 100% | 3.23 |

Paired per-seed differences in AUC (`genes_hit_paired_differences.csv`):

| comparison | top decile, corrected | top quartile, corrected | top decile, raw |
|---|---|---|---|
| 4 vs random | +0.082 (0.073 to 0.091), 30/30 seeds | +0.105 (0.100 to 0.111), 30/30 | +0.077 (0.069 to 0.085), 30/30 |
| 4 vs best cheap heuristic (2a) | **+0.011 (0.006 to 0.016)**, 22/30 | +0.020 (0.017 to 0.023), 30/30 | +0.014 (0.009 to 0.019), 24/30 |
| 4 vs 2b | +0.037 (0.024 to 0.050) | +0.044 (0.037 to 0.051) | +0.032 (0.021 to 0.043) |
| 4 vs 3 (uncertainty vs exploit) | -0.004 (-0.009 to +0.000), 11/30 | -0.001 (-0.004 to +0.002) | -0.004 (-0.009 to +0.001) |

At the 500-experiment budget (primary definition) strategy 4 has found 11.3 percentage points more of the hits than random
(10.1 to 12.5) and 4.4 more than control expression (3.6 to 5.3); strategy 4 minus strategy 3 is -0.6 points (-1.4 to +0.2).
The model's edge over the heuristic is real but small, and it is almost entirely the value of the target gene's baseline
expression and co-expression: the GP restricted to control features (AUC 0.262) is as good as the full GP (0.266 exploit, 0.262 UCB), so
the features built from revealed profiles add nothing. Variants (EI, UCB(2), RF) are within 0.01 AUC of strategy 4.

## Results: predicting the untested (`genes_error_*.csv`)

Held-out test genes (primary), unexplained signal energy at 100 and 500 experiments and averaged over rounds:

| strategy | at 100 | at 500 (95% interval) | mean over rounds |
|---|---|---|---|
| 1 random | 0.866 | 0.825 (0.818-0.832) | 0.839 |
| 2a control expression | 0.884 | 0.820 (0.813-0.827) | 0.846 |
| 2b co-expression neighbours | 0.880 | 0.831 (0.822-0.839) | 0.850 |
| 2c diversity (k-center) | 0.873 | 0.825 (0.816-0.833) | 0.839 |
| 3 GP exploit | 0.879 | 0.818 (0.810-0.825) | 0.842 |
| 4 GP + UCB | 0.880 | 0.818 (0.810-0.826) | 0.842 |
| 5 GP pure uncertainty | 0.878 | 0.826 (0.817-0.836) | 0.841 |
| reference: no model, mean profile of tested genes | 0.894 | 0.884 | |

* Learning from revealed genes helps a little (0.884 for the mean profile, 0.82-0.83 for the GP at 500), and the error is
  still falling at 500 experiments, but **no acquisition beats random**. The pure-uncertainty strategy is +0.001
  (-0.005 to +0.008) versus random at 500 and +0.002 (0.000 to +0.004) worse than k-center on the average over rounds;
  UCB is 0.007 better than random at 500 (-0.012 to -0.003, 22/30 seeds) but 0.003 worse on the average over rounds
  (-0.001 to +0.007), i.e. random selection is best early and the model-guided picks only catch up. All differences are
  under 0.01 on an error of 0.82-0.88.
* Error on genes **still untested** (the literal reading of objective B) is lower for random (0.817 at 500) than for every
  other strategy (0.88-0.905; differences +0.065 to +0.087, 30/30 seeds). That is a selection effect, not a better model:
  the other strategies remove the high-effect genes first, so what remains has less signal energy and a larger noise
  share, and relative error rises. This is why the held-out set is primary.
* The model is weak: per-gene profile correlation on held-out genes is about 0.28 and 82% of the signal energy is unexplained.

## Is the uncertainty calibrated? (`genes_calibration_*.csv`)

* Hits model (strategy 4, log-magnitude, untested genes pooled over rounds and seeds): 68% intervals cover 58% of outcomes and
  95% intervals cover 91%; mean z^2 = 2.6 (calibrated = 1); RMS error is **flat across predicted-sd bins** (0.527, 0.521,
  0.524, 0.525, 0.524 from the lowest to the highest sd quintile); rank correlation of sd with |error| = 0.01. The mean is only
  weakly predictive (Spearman 0.27 with the truth over untested genes). The sd tells UCB nothing, which is why UCB equals exploit.
* Profile GP sd (strategy 5, held-out genes): rank correlation of sd with squared error = 0.07 (0.20 when training genes are a
  random sample, as under strategy 1). The sd mostly reflects distance from tested genes in feature space, not where the model is wrong.

## Caveats

* The pool is smaller and more filtered than it sounds. Replogle's essential screen is about 2,000 genes the authors
  expected to be essential in K562, not the 20,000-gene genome and not combinations; effects are large and common. A genome-scale pool would have a lower hit rate, and
  whether the model's modest enrichment persists there is untested.
* Hits are hard to anticipate from what the rules allow. Anything beyond control-cell data and the revealed profiles (gene
  ontology, protein complexes, pretrained embeddings) was excluded by design and would plausibly help much more than
  anything here; the 1.4x versus 3.2x gap to the oracle says how much information is missing. **The third benchmark below tests exactly this** (same protocol, public knowledge added).
* One screen, 30 seeds: the intervals reflect the seed set, held-out split and tie-breaks, not other screens or cell lines.
  Batch size 50, seed 50 and budget 500 were chosen once; the budget stops at 25% of the pool so time-to-80% is censored.
* The noise floor assumes perturbed cells have the control variance per gene; it is an estimate, and the denoised errors
  inherit it. Perturbations with < 20 cells (36, probably the strongest fitness effects) were dropped, which removes some
  likely hits from the pool. The panel is control-variable genes, which may miss genes that only respond to perturbation.
* Model-free baselines were not tuned either (k=5 neighbours, top-quartile "hit so far", highest expression first rather than
  lowest). The expression-sign choice was made up front; the correlation of target expression with magnitude is positive (+0.19).
* The revealed-response features for a training gene use a response matrix that includes that gene's own profile in the
  singular-vector fit (its own target entry is zeroed). A candidate's features never involve its own profile. The control-only
  ablation matching the full model suggests this does not matter here.

## Verdict: does the thesis look different on a large pool?

Somewhat, in the model's favour but not by much. On Norman the model with uncertainty lost to the greedy-on-singles heuristic;
on Replogle it beats the best cheap heuristic (control expression) by +0.011 AUC (0.006 to 0.016) and four points of hits at 500
experiments, and random by +0.082 (0.073 to 0.091). Still: (1) the absolute enrichment is 1.4x versus 3.2x for an oracle,
so this narrows the space only a little; (2) the part of the thesis that rests on uncertainty is not supported on either
benchmark, UCB is indistinguishable from exploit here (-0.004, -0.009 to 0.000) and its sd does not track error; (3) the "which
experiments teach the most" question has a negative answer here, since neither uncertainty nor diversity sampling beats random
choice for predicting held-out genes. A proposer that uses controls-only features and exploits is the version this data supports.

---

# Third benchmark: does public prior knowledge close the gap? (Replogle 2022, same protocol)

The gene benchmark above barred the proposer from all outside knowledge and reached 1.4x enrichment against 3.2x for the
oracle. This run lets it use existing public biology (Gene Ontology, protein complexes, STRING, Reactome, DepMap
gene effect, GenePT embeddings) and asks two questions: does that close a meaningful part of the gap, and does a model then
beat cheap rules that use the same knowledge?

**Result.** Yes to the first, yes (modestly) to the second, no to everything that was not knowledge.

* **Knowledge closes about 60% of the enrichment gap** (random 1.04x to oracle 3.23x at 500 experiments): the model with
  knowledge reaches **2.34x** and finds 72% of the top-decile genes in 500 experiments, against 1.43x and 44% for the best
  knowledge-free model and 1.04x / 32% for random. In AUC it closes 38.5% of the random-to-oracle gap (37.2% to 39.7%), against 13% before.
* **Most of that is the knowledge, not the model.** A rule with no model and no learning from the screen ("average rank of DepMap
  essentiality, complex size, STRING degree") already reaches 1.96x (AUC 0.374). The learned model beats that best rule by
  **+0.057 AUC (0.051 to 0.063), better in 30/30 seeds, and 11.8 points more hits at 500 experiments (11.2 to 12.5)**. Ridge regression on the same
  features gets 0.421 and a random forest 0.427 (GP 0.430), so what pays is fitting the weights, not the Gaussian process.
* **Learning from the revealed profiles adds nothing; uncertainty adds nothing.** Removing the revealed-profile features changes AUC by
  +0.001 (-0.003 to +0.006); the model on knowledge features alone is the best one (0.444). UCB is *worse* than exploit on AUC
  (-0.008, -0.013 to -0.003) and equal on enrichment. The predictive sd is only weakly related to error (rank correlation 0.07).
* **For predicting untested genes (objective B), knowledge features improve the predictor** (random selection: unexplained signal
  0.825 with the original features, 0.709 with knowledge) **but no acquisition beats random selection** (uncertainty +0.014 worse,
  diversity +0.012 worse, over 30 seeds).

Reproduce (about 1.1 h on 10 cores after the downloads):

```bash
uv run python scripts/fetch_public_screens.py replogle2022_k562_essential
uv run python scripts/fetch_knowledge_sources.py            # ~1.1 GB, sha256-pinned, git-ignored under data/knowledge/
uv run python scripts/build_knowledge_base.py               # 2 min -> data/knowledge/kb.npz (+ audit.json)
uv run python scripts/run_propose_knowledge_benchmark.py    # know_*.csv, benchmark_knowledge.{json,png}
uv run python scripts/run_knowledge_controls.py             # post-freeze controls: shuffled knowledge, cheaper models
```

Code: `src/cassette/propose/{knowledge,knowledge_strategies,knowledge_benchmark}.py`; CLI `cassette propose benchmark-knowledge`. The
earlier tables are untouched: the four existing strategies that had to be re-run (random, control expression, k-center, GP
uncertainty) reproduce their committed per-seed results to 1e-16 (`know_reproducibility.csv`); the other earlier strategies are read from
`genes_hit_runs.csv` (same seeds, same splits). Figure: `benchmark_knowledge.png`.

## Protocol (frozen in code before the reported run: commit 285df3d, `PROTOCOL_KNOWLEDGE`)

* Identical to the gene benchmark: 2,021 perturbations, 20% held out per seed, 50 random seed genes, batches of 50, budget 500, 30 seeds
  (0-29), noise-corrected magnitude, top decile primary (top quartile and raw norm as sensitivity), same evaluators and metrics, same 95% t-intervals over seeds.
* Development used seeds 1000-1005 only. On them I ran the knowledge-only rules, the headline models and the ablations once (the numbers
  were already encouraging: model about 2.3x), picked the **best knowledge-only rule (`h_composite`) on those seeds** and froze the rest.
  I noticed on the dev seeds that the knowledge-only model was a little better than the full one; the full model stayed the headline, as declared.
* Knowledge sources (`scripts/fetch_knowledge_sources.py` records URL, version, licence and sha256 of every file; `--verify` re-checks them):

| source | version | licence | features per gene (fixed up front) |
|---|---|---|---|
| Gene Ontology annotations (GOA human) + ontology | GO release 2026-08-05, GAF 2026-05-21 | CC BY 4.0 | log #terms + 8 SVD components of the idf-weighted gene x term matrix (terms with 15-300 genes, propagated to ancestors) |
| Complex Portal (human) | release 2026-11-20 | CC0 | in complex, log #complexes, log max and mean complex size |
| STRING (human) | v12.0 | CC BY 4.0 | log degree, log weighted degree, 8 spectral components; edges >= 0.4 from five channels (see below) |
| Reactome | release 99 | CC0 | log #pathways + 8 SVD components |
| DepMap CRISPR gene effect (Chronos), 1,178 lines | 24Q4 via figshare | CC BY 4.0 | mean, min, sd, share of lines dependent, 6 PCs across lines |
| GenePT (ada-002 embeddings of NCBI gene summaries) | Zenodo 10833191 | CC BY 4.0 | 8 principal components |

  Skipped: CORUM (licence limits commercial reuse; Complex Portal covers the same ground), the DepMap portal download (bot check; same release on figshare),
  Geneformer and scGPT embeddings (need a model run and were trained on single-cell corpora that cannot be audited for this screen), anything needing registration.
  Genes absent from a source get zeros (counts) or the block mean plus an "absent" flag (DepMap, GenePT). 99.95% of the perturbations are found in at least one source;
  coverage per source: GO 99%, GenePT 99%, STRING 97%, DepMap 96%, Reactome 82%, Complex Portal 59%.
* Strategies: **(a) knowledge-only rules, no model, no learning from the screen**: `h_depmap_*` (most essential first), `h_complex` (largest complex first),
  `h_string` (highest degree first), `h_composite` (mean percentile rank of the three), `h_composite_expr` (plus control expression); **(b)** `gpk_exploit` = GP on control + revealed-profile +
  all knowledge features; **(c)** `gpk_ucb` = the same with UCB (kappa 1); **(d)** for objective B, `gpk_uncertainty` (largest predictive sd of the profile GP with knowledge features) and
  `kb_kcenter` (model-free diversity in control + knowledge space, the fair rule-based comparator), scored by the original evaluator and by the same evaluator plus knowledge features.
  Ablations (exploit): knowledge only, no revealed-profile features, one source at a time, leave one source out, DepMap with all lines.

## Circularity: could a source contain the answer?

The test is whether a source was built from this Replogle dataset or from K562 Perturb-seq, and how closely its scores track the screen's own outcome
(`benchmark_knowledge.json`, `diagnostics`, evaluation side only; a gene-level source cannot leak which genes were revealed, so the leakage tests cannot catch it; the new tests
add a check that flags a source whose score is almost the outcome).

| source | built from this screen or K562 Perturb-seq? | checked | verdict |
|---|---|---|---|
| GO annotations | No (literature curation and electronic inference) | 0 of 906,445 annotation rows cite the Replogle paper (PMID:35688146); would be dropped | low risk |
| Complex Portal | No (manual curation) | 0 of 2,533 complexes cite the paper | low risk |
| STRING v12 | Not from Perturb-seq, but two channels can contain expression data and text | **coexpression and textmining channels dropped**: 1,154,628 directed edges supported only by them were excluded; kept neighbourhood, fusion, co-occurrence, experiments, curated databases | low risk after the filter |
| Reactome | No (curation) | none needed | low risk |
| **DepMap CRISPR gene effect** | **Not Perturb-seq, but K562 knock-out fitness is in it: same cell line, closely related phenotype** | best single predictor (Spearman -0.52 with the effect magnitude; K562's own score -0.51). Headline model uses the variant with **K562 and all 41 other myeloid lines removed (42 of 1,178)**; results below for all lines, K562 removed and myeloid removed | could contain a proxy; the removal makes no difference (below) |
| GenePT | No (text embedding of NCBI gene summaries) | 0 of 33,703 summaries mention K562 or Perturb-seq; the embedding model's own training data cannot be audited | low risk, small contribution |

DepMap variants (30 seeds, top-decile AUC): rule `h_depmap` all lines 0.364, K562 removed 0.365, myeloid removed 0.365 (all minus myeloid: -0.001, -0.001 to 0.000); K562's own score alone 0.336 (**worse**, -0.029; -0.032 to -0.027).
Model: all lines 0.431, myeloid removed 0.430 (difference 0.000, -0.002 to +0.003). So the signal is **general essentiality, not K562-specific data**: nothing is lost
by removing K562 and its relatives. Two cautions: (i) the benchmark's pool is itself "genes essential in K562", a selection made by the screen's authors from K562 fitness data, which no source choice
removes; (ii) every source is a 2023-2026 release, later than the paper, so a real 2021 proposer would have had older versions (the contamination checks above are what bound this).
No source's scalar score reaches |Spearman| 0.7 with the outcome (largest: DepMap mean, -0.52), so the audit flags nothing.

**Negative control (added after the freeze, `know_controls_*.csv`):** the same strategies with the knowledge **shuffled across genes**. The model drops to AUC 0.259 (-0.171, -0.183 to -0.160 against the real
knowledge) which is its knowledge-free level (0.266; -0.007, -0.015 to 0.000), and the rules fall to or below random (composite 0.136, random 0.180). The gain is about which gene is which.

## Results: hit finding (30 seeds, top decile, noise-corrected; mean and 95% interval)

Enrichment = share of available hits found divided by the share of the pool tested. At 100 and 200 experiments, 50 of them are the shared random seed set, so early enrichment is damped for every strategy (the oracle reaches 5.5x and 7.7x).

| strategy | AUC | hits found at 100 / 200 / 500 | enrichment at 100 / 200 / 500 | share of random-to-oracle AUC gap closed |
|---|---|---|---|---|
| random | 0.180 (0.171-0.189) | 7.1% / 13.4% / 32.2% | 1.14 / 1.08 / 1.04 | 0 |
| control expression (cheap heuristic, no knowledge) | 0.251 (0.247-0.256) | 12.5% / 20.8% / 39.1% | 2.02 / 1.69 / 1.26 | 11% |
| previous best model: GP exploit (no knowledge) | 0.266 (0.260-0.273) | 11.3% / 21.7% / 44.1% | 1.82 / 1.76 / 1.43 | 13% |
| previous headline: GP+UCB (no knowledge) | 0.262 (0.257-0.268) | 11.8% / 21.9% / 43.5% | 1.91 / 1.77 / 1.41 | 13% |
| rule: DepMap essential first (myeloid removed) | 0.365 (0.360-0.370) | 12.6% / 28.0% / 60.0% | 2.04 / 2.27 / 1.94 | 28% |
| rule: largest complex first | 0.318 (0.313-0.324) | 8.3% / 22.2% / 60.1% | 1.35 / 1.79 / 1.95 | 21% |
| rule: STRING degree first | 0.295 (0.291-0.300) | 11.2% / 24.9% / 49.4% | 1.82 / 2.02 / 1.60 | 18% |
| **best knowledge-only rule: composite** (chosen on dev seeds) | **0.374** (0.368-0.379) | 14.9% / 30.5% / 60.5% | 2.40 / 2.47 / 1.96 | 30% |
| **GP exploit + knowledge** | **0.430** (0.423-0.438) | 13.9% / 32.6% / 72.4% | 2.25 / 2.64 / 2.34 | **39%** |
| GP+UCB + knowledge | 0.423 (0.416-0.430) | 13.1% / 31.6% / 72.6% | 2.12 / 2.56 / 2.35 | 37% |
| GP on knowledge features only (ablation) | 0.444 (0.437-0.451) | 14.6% / 34.0% / 73.3% | 2.36 / 2.75 / 2.37 | 41% |
| ridge / random forest on the same features (post-freeze control) | 0.421 / 0.427 | | 2.24, 2.37 / 2.55, 2.73 / 2.29, 2.29 | |
| oracle (reference) | 0.830 (0.827-0.833) | 34.3% / 95.7% / 100% | 5.54 / 7.73 / 3.23 | 100% |

Enrichment at 500 closes 59% (58%-61%; random to oracle) of the random-to-oracle gap for the knowledge GP, 42% for the composite rule, 17% for the knowledge-free GP. The other hit definitions give the same order (top quartile: knowledge GP 0.380 vs composite 0.354 vs
knowledge-free GP 0.280, random 0.174; raw norm: 0.421 / 0.365 / 0.259 / 0.178); the model's lead over the composite rule is +0.026 AUC on the quartile definition (0.023 to 0.030) and +0.056 on the raw norm (0.049 to 0.062).

Paired per-seed differences in AUC (top decile; `know_hit_paired.csv`; "better in" is the number of seeds out of 30):

| comparison | AUC difference (95% interval) | better in | hits found at 500 (points) | enrichment at 500 |
|---|---|---|---|---|
| knowledge GP exploit vs **best knowledge-only rule** (composite) | **+0.057 (0.051 to 0.063)** | 30 | +11.8 (11.2 to 12.5) | +0.38 (0.36 to 0.41) |
| knowledge GP+UCB vs composite rule | +0.049 (0.043 to 0.055) | 30 | +12.1 (11.3 to 12.8) | +0.39 (0.36 to 0.42) |
| knowledge GP exploit vs best single rule (DepMap, myeloid removed) | +0.065 (0.060 to 0.070) | 30 | +12.4 (11.5 to 13.3) | +0.40 (0.37 to 0.43) |
| knowledge GP exploit vs **previous best model** (GP exploit, no knowledge) | **+0.164 (0.155 to 0.173)** | 30 | +28.3 (27.0 to 29.5) | +0.91 (0.87 to 0.96) |
| knowledge GP+UCB vs previous headline (GP+UCB, no knowledge) | +0.161 (0.153 to 0.168) | 30 | +29.1 (28.1 to 30.0) | +0.94 (0.91 to 0.97) |
| knowledge GP exploit vs random | +0.250 (0.240 to 0.260) | 30 | +40.1 (38.7 to 41.6) | +1.30 (1.25 to 1.34) |
| knowledge GP exploit vs control expression | +0.179 (0.171 to 0.187) | 30 | +33.3 | +1.08 |
| composite rule vs random | +0.193 (0.183 to 0.204) | 30 | +28.3 (26.9 to 29.7) | +0.91 (0.87 to 0.96) |
| knowledge GP exploit vs oracle | -0.399 (-0.406 to -0.393) | 0 | -27.6 | -0.89 |

**Does learning from revealed results now add anything?** Two different things, with different answers.
(1) *Fitting the model to the revealed outcome values* adds a lot over a fixed rule: GP without revealed-profile features minus composite rule is +0.058 AUC (0.052 to 0.065), ridge minus rule +0.048 (0.042 to 0.054).
(2) *The revealed-profile features* (how the target's own expression responded in tested perturbations, loadings on the response components) add **nothing**: with minus without = -0.001 (-0.006 to +0.003); the knowledge-only GP is better than the full model by 0.013 (0.008 to 0.019), so those features slightly hurt.

**Does uncertainty now help?** No. UCB minus exploit: AUC -0.008 (-0.013 to -0.003), enrichment at 500 +0.007 (-0.014 to +0.028), hits at 500 +0.2 points (-0.4 to +0.9). The sd is somewhat more informative than before
but still a weak guide to error: for the hits model on untested genes, 68% intervals cover 60% of outcomes and 95% intervals cover 91% (mean z^2 1.38, was 2.6 without knowledge); RMS error rises from 0.437 to 0.498 across predicted-sd quintiles (was flat);
rank correlation of sd with |error| 0.07 (was 0.01); the mean is much better ranked (Spearman with truth 0.51, was 0.27). The knowledge GP is over-confident at low sd and well calibrated at high sd.

## Which source carries the gain (ablation, exploit, 30 seeds; AUC difference, 95% interval)

| model | AUC | one source added to control + revealed features, versus knowledge-free GP exploit (0.266) | one source removed from the full model (0.430) |
|---|---|---|---|
| DepMap | | **+0.103 (0.096 to 0.109)** (AUC 0.369) | **-0.032 (-0.038 to -0.025)** (0.399) |
| STRING | | +0.070 (0.061 to 0.079) (0.337) | -0.006 (-0.012 to -0.001) (0.424) |
| Complex Portal | | +0.070 (0.062 to 0.078) (0.337) | -0.008 (-0.013 to -0.004) (0.422) |
| Reactome | | +0.037 (0.029 to 0.044) (0.303) | +0.001 (-0.003 to +0.004) (0.431) |
| GenePT | | +0.031 (0.024 to 0.039) (0.298) | -0.005 (-0.010 to 0.000) (0.426) |
| GO | | +0.018 (0.012 to 0.023) (0.284) | -0.007 (-0.010 to -0.005) (0.423) |

DepMap is the single most valuable source, but it is not alone: without it the model still reaches 0.399 (2.13x), far above the knowledge-free 0.266, because the other five sources are largely redundant with one another (dropping any single one of them costs 0.008 or less).
Every source helps on its own; only DepMap is individually indispensable.

## Objective B: predicting untested genes (`know_error_*.csv`)

Held-out test genes (the same 404 whatever the strategy chose), unexplained denoised signal energy at 500 experiments, mean and 95% interval over 30 seeds. "Original" is the evaluator of the earlier benchmark; "knowledge" adds the knowledge features to the same evaluator.

| strategy | original evaluator | knowledge evaluator |
|---|---|---|
| random | 0.825 (0.818-0.832) | **0.709** (0.702-0.717) |
| control expression | 0.820 (0.813-0.827) | 0.723 (0.716-0.731) |
| k-center (control features) / k-center in knowledge space | 0.825 / 0.824 | 0.724 / 0.721 |
| profile-GP uncertainty (control + revealed features) / with knowledge features | 0.826 / 0.828 | 0.727 / 0.723 |
| composite rule | 0.876 | 0.710 (0.702-0.719) |
| GP exploit + knowledge / GP+UCB + knowledge | 0.891 / 0.890 | 0.706 (0.697-0.715) / 0.701 (0.694-0.709) |
| reference: predict the mean profile of the tested genes (random selection; 0.89-0.98 for the other strategies' samples) | 0.884 | |

* Knowledge features **do** improve prediction of unseen perturbations: unexplained signal falls from 0.825 to 0.709 for random selection (the same with DepMap all lines: 0.708). The gain is the same size for every selection strategy.
* **No acquisition beats random selection for B.** Under the knowledge evaluator, relative to random at 500 experiments (error difference, lower is better): knowledge uncertainty +0.014 (0.008 to 0.020; worse),
  knowledge k-center +0.012 (0.007 to 0.017; worse), GP+UCB -0.008 (-0.014 to -0.002; better at 500 but +0.006 worse averaged over rounds), GP exploit -0.003 (-0.010 to +0.004), composite rule +0.001 (-0.005 to +0.008).
  Knowledge uncertainty versus knowledge k-center: +0.002 (-0.002 to +0.006): the model-based acquisition gives nothing over the diversity rule. The profile GP's sd is unrelated to its error (rank correlation 0.006).
* Selecting for hits hurts the original (knowledge-free) evaluator badly (0.89 against 0.825 for random) because it samples only strong-effect genes; the knowledge evaluator removes that penalty (0.706 against 0.709).
* Error on genes still untested is selection-confounded as before (random 0.707, hits-oriented strategies 0.92-0.94) and is shown only for completeness.

## Caveats

* **One screen, one kind of pool.** The 2,021 genes are those Replogle's authors expected to be essential in K562, so essentiality scores rank *within* an essential set; in a genome-scale pool a knowledge rule would also have to separate essential from
  non-essential genes (probably easier, but untested). The pool selection is itself a use of K562 fitness knowledge.
* **The knowledge-only rules are untuned equal-weight rank averages of three scores, fixed on dev seeds.** A rule with fitted weights is no longer a "cheap rule": ridge on the same features is such a rule with fitted weights and it
  recovers almost all of the model's lead (0.421 vs 0.430 vs the rule's 0.374). The honest summary is that the lead belongs to *fitting* the combination to the screen's revealed outcomes, which any regression does.
* The objective is a magnitude: larger transcriptional response, noise-corrected. Essential genes (ribosome, proteasome, polymerase) produce large responses by biology, so essentiality is a very natural predictor. Other objectives (a specific pathway, a phenotype score) may not behave this way.
* Source versions are 2023-2026 releases, newer than the paper; contamination is bounded by the checks above, not eliminated (GenePT's embedding model cannot be audited; annotation curators may have read the paper).
* 30 seeds vary the seed set, split and tie-breaks; they say nothing about other screens. The seed set is 50 random genes, batch 50, budget 500, as before; these were not re-tuned.
* The ridge / random forest / shuffled-knowledge controls were added after the protocol was frozen (clearly marked; they use the same seeds). The ablation list has 15 models and many comparisons; none was used to choose the headline.
* The B evaluator with knowledge features is my choice; its improvement (0.825 to 0.709) says the knowledge is informative about profiles, not that a downstream user's model would gain as much.

## Verdict

Does prior knowledge close the gap? **Substantially, yes**: from 17% to 59% of the enrichment gap at 500 experiments (1.43x to 2.34x against the oracle's 3.23x), on 30/30 seeds, with the gain
lost completely when knowledge is shuffled across genes and unchanged when K562 and all myeloid lines are removed from DepMap. Does the model then clearly beat the cheap knowledge-using heuristics? **Yes, modestly and for an unglamorous reason**:
+0.057 AUC and +11.8 points of hits at 500 over the best rule in 30/30 seeds, but ridge regression gets most of it, the revealed-profile features contribute nothing, uncertainty-aware acquisition does not help, and on
the "predict the untested" objective no acquisition beats random. The claim "a model narrows the candidate space better than cheap rules" is therefore supported here in its narrow form (a model fitted to revealed
outcome values, using public knowledge, beats equal-weight rules on the same knowledge), and not supported in its stronger forms (uncertainty guided, or learning from the profiles). It rests on one screen with a favourable pool and objective.

## Files (this section)

`know_hit_table.csv` (all strategies, three hit definitions, incl. enrichment), `know_hit_runs.csv` (per seed; earlier strategies read from `genes_hit_runs.csv`), `know_hit_paired.csv`, `know_gap_closed.csv`,
`know_hit_curves.csv`, `know_error_{runs,summary,paired,curves}.csv` (evaluator column: blank = original, `k_` = with knowledge, `kall_` = with DepMap all lines), `know_calibration_*.csv`,
`know_reproducibility.csv`, `know_controls_{summary,paired,runs}.csv`, `benchmark_knowledge.json` (protocol, circularity audit, per-source coverage and correlations, tables), `benchmark_knowledge.png`.

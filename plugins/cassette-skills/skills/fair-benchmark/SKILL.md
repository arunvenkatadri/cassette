---
name: fair-benchmark
description: Set up leakage-safe train/validation/test splits for a perturbation-response benchmark (Perturb-seq / CRISPR screen data) with the Cassette command-line tool, and explain the choice. Use when someone wants to train or evaluate a model on screen data, asks how to split, or reports suspiciously good held-out performance.
---

# Fair benchmark splits

A random cell-level split leaks. Cells from the same perturbation, cell line or donor end up in both train and test, and the model is graded on what it has already seen. Cassette splits hold out **whole groups**, and every split is checked for leakage. This skill uses the Cassette command-line tool, which is installed separately.

## Before you start

Check that the Cassette command-line tool is installed:

```bash
cassette --version
```

The command should print one line that starts with the word cassette and a version number. If the shell reports that the command
was not found, or it prints anything else (another program may share the name), stop here. Tell the user that this skill needs the
Cassette command-line tool, which is installed separately, and give them the link to its page on PyPI,
https://pypi.org/project/cassette-bio/ (the package is named cassette-bio; it provides the command and needs Python 3.11 or
newer). Only give them the link. Do not try to install it yourself, do not open or fetch the link yourself, do not look for other
copies, and do not suggest a random split instead. Once the tool is installed, they can run this again.

## 1. Choose what to hold out from the scientific question

Ask what the model must generalise to, then map the answer:

| The model must predict... | Hold out | Column |
| --- | --- | --- |
| Effects of genes it has never seen perturbed | `perturbation` | `targets` (all guides and elements of a gene go together; combinations are held out by gene) |
| Effects in a cellular context it has never seen | `cell_line` | `cell_line` |
| Effects in individuals it has never seen | `donor` | `donor_id` |

If the user cannot say, default to `perturbation`, and state that this is the assumption. Holding out one axis does not hold out the others. For example, a perturbation split still shares cell lines between train and test. Say so.

## 2. Check the data supports it

- Validate first with the `record` skill. Rows with no value for the holdout column are rejected, not guessed. Fix or drop them.
- You need enough groups. A test set with one cell line or donor gives a noisy estimate. Say how many groups each split gets.
- Controls: when holding out perturbations, controls go to train by default, so every split's baseline comes from training data. Mention this.
- Guessed metadata: check `field_provenance` in the validation report. If a value the model conditions on (cell line, cell type, timepoint, MOI) is `guessed`, say the benchmark inherits that uncertainty.
- Multiplets: if the data has `guide_assignment`, recommend training and evaluating on `single` cells.

## 3. Make the split

```bash
cassette split <input> --by <holdout> --test 0.2 [--val 0.1] --seed <seed> -o <split file> --json
```

Ask the user where the split file should go, and check that it does not already exist (the split command replaces an existing file without asking). Use a validation fraction if hyperparameters will be tuned. Never tune on test. Record the seed. Read the written file (columns `id` and `split`) to confirm that every row has a split.

To ship the split with the data, use the export command (or the `dub` skill) with the `--split-by` option. That adds a `split` column and records the parameters and the passed leakage check in the provenance manifest.

## 4. Explain the choice

Tell the user:

- What was held out and why it matches their question.
- Which groups landed in each split (`groups`), with counts (`n_groups`, `n_rows`).
- That the leakage check passed (the command stops with an error otherwise).
- What the split does **not** protect against (other shared axes, batch effects shared across splits).
- How to reproduce it (the input checksum from the manifest, plus holdout, fractions and seed).

For several random seeds or cross-validation over groups, run the split with different seeds and report the variance across them, not just the best seed.

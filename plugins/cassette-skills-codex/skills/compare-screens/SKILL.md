---
name: compare-screens
description: Decide whether two or more perturbation screens (Perturb-seq / CRISPR, as .h5ad or design files) can be pooled or compared, and how, using the Cassette command-line tool. Use when someone wants to combine, integrate, meta-analyse or benchmark across screens, or asks whether screens are comparable.
---

# Can these screens be pooled?

Always run the Cassette comparison first and base the decision on its output, not on file names or assumptions. This skill uses the Cassette
command-line tool, which is installed separately.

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
copies, and do not judge comparability without the tool's report. Once the tool is installed, they can run this again.

## Run the comparison

```bash
cassette compare --json <screen1> <screen2> [more screens]
```

The paths are design files (CSV or TSV) or `.h5ad` files. The report lists `shared`, `differ` and `not_recorded` variables, an entry per
variable in `variables` (with `values`, `provenance`, `guessed_for` and a `note`), `perturbation_overlap`, `guide_qc` and `guessed`.

## Always surface the warnings

Show every variable in `differ` and `not_recorded`, with its per-screen values and the tool's note, even when the user only asked "can I pool these?". Do not summarise them away.

## Say which values are guesses

Each variable has per-screen `provenance` (`read`, `inferred`, `curated`, `guessed`, `missing`, `not_applicable`), and `guessed` lists the variables whose value is a guess for some screen. A guessed value is not evidence: a "shared" variable that rests on a guess is unverified, and a difference may be an artefact of the guess. Name the screen, the value and the source of the guess, and ask for the primary source before relying on it.

## Never pool silently

If **MOI, donor, cell line or protocol** differ, or are not recorded for any screen, do not say the screens can simply be pooled, and do not write code that concatenates them without addressing it. Instead, recommend one of these options and say which:

| Situation | Recommendation |
| --- | --- |
| Cell line differs | Do not pool for per-gene effect estimates. Analyse per cell line and compare effects, or model cell line explicitly, and hold out by cell line when testing transfer. |
| Donor differs | Treat donor as a batch or random effect. Never let one donor's cells sit in both train and test (the `splice` skill with holdout `donor`). |
| MOI differs | Restrict to cells with a single guide where possible. Otherwise include MOI as a covariate. High-MOI single-guide effects are diluted. |
| Protocol or chemistry differs | Expect batch effects in detection and depth. Integrate with batch correction and check that controls from each screen overlap after correction before trusting pooled effects. |
| Cell type or differentiation state differs | Treat like a cell-line difference, even when the parent cell line is shared. |
| Control type differs (non-targeting vs safe-targeting) | Baselines differ. Normalise each screen to its own controls, or restrict to the shared control type. |
| Guides per vector differs (dual vs single guide) | Effect sizes are not directly comparable; compare directions or ranks, or model the vector design. |
| Guide-assignment QC recorded for some screens only | Restrict the screens that have it to single-guide cells and say the others may contain multiplets. |
| Not recorded | Say the comparison cannot be verified. Ask for the metadata before pooling. |

Other differences (timepoint, perturbation type, dose, guide library) also matter. Explain each using the tool's note, and suggest restricting to the matched subset when there is overlap (status `overlapping`).

## Perturbation overlap

Report shared target genes and the Jaccard index from `perturbation_overlap`. Per-gene comparisons are only possible for the shared genes. A screen with no controls cannot be put on a common baseline.

## Output

End with a clear verdict:

- **Poolable as is.** Only when everything above is shared and recorded.
- **Poolable with adjustments.** List them.
- **Not poolable for this purpose.** Say why, and what analysis to do instead.

Keep the verdict separate from the evidence so the scientist can disagree with it.

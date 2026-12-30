---
name: curate-screen
description: Walk a scientist from a raw perturbation-screen design file (CSV/TSV from a lab sheet or LIMS export) to a validated Cassette design, using the Cassette command-line tool. Use when someone has a guide/sample sheet for a Perturb-seq or CRISPR screen and wants it cleaned, mapped to the schema, or made model-ready.
---

# Curate a screen design

The goal is a design file that the Cassette validator accepts with zero errors, and with every remaining warning either fixed or consciously
accepted by the scientist. This skill uses the Cassette command-line tool, which is installed separately.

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
copies, and do not curate the file without the validator. Once the tool is installed, they can run this again.

## Steps

1. **Look before changing anything.** Read the header and the first rows of the raw file. Never modify the original. Propose a new file for the curated version (for example the original's name followed by `.curated.csv`) and one for the provenance sidecar described below, check that neither exists yet, and get the user's agreement before writing them.
2. **Map columns to the schema (v2).** Ask the tool for the canonical columns and their accepted synonyms:

   ```bash
   cassette schema
   ```

   Write `schema_version` = 2 on every row. Required: `guide_id`, `targets`, `perturbation_type`. Model-relevant: `cell_line`, `timepoint`, `replicate`, `sequencing_run_id` or `gem_well`, plus `moi` (genetic) or `dose` and `dose_unit` (compound). Also `donor_id` (primary cells), `plate` and `well`, `pool_id`, `protocol`. Rename only columns whose meaning is unambiguous. Ask about the rest. Unknown columns can stay; they are kept as extra metadata.
   - **Dual-guide vectors:** `guide_id` is the vector; list its guides in `guides`, separated by `;`.
   - **Combinations:** put every targeted gene in `targets` (`KLF1;SET`). Do not invent `A+B` labels.
   - **Element:** the TSS, promoter or enhancer a guide targets (`P1`, `P2`) goes in `target_element`, not in the gene name.
   - **Batch units:** a 10x lane, GEM well or gem group goes in `gem_well`. It is not a `sequencing_run_id` and not a `replicate`. If it is unclear which one a "batch" column is, ask.
   - **Cells:** the parent line goes in `cell_line`; a cell type or differentiation state goes in `cell_type`.
   - **Controls:** set `control_type` (`non_targeting`, `safe_targeting`, `other`) when the label does not make it clear.
   - **MOI:** a number if one is known; `low` or `high` if the source only says that.
   - **Guide-assignment QC** (cell-level tables): `guide_assignment` (`single`, `multiplet`, `unassigned`, `low_confidence`), `n_guides_detected`, `guide_confidence` (0 to 1).
   - A v1 file (no `schema_version` column) can be converted first. The upgrade command writes a v2 copy to a path the user has agreed, refuses to replace an existing file, and never changes the original:

   ```bash
   cassette upgrade <design> -o <upgraded design>
   ```

3. **Validate** the curated file and read the JSON report (the exit status is 1 while it has errors, which is expected):

   ```bash
   cassette validate --json <curated file>
   ```

4. **Fix errors one class at a time** and validate again after each pass:
   - Unknown `perturbation_type`: map lab terms to `crispr_ko`, `crispri`, `crispra`, `base_edit`, `prime_edit`, `shrna`, `sirna`, `orf_overexpression`, `compound` or `control`. Confirm any mapping that is not obvious.
   - Unparseable `timepoint`: use `48h`, `7d`, `90min`.
   - Bad `well`: plate positions are `A01` to `P24`.
   - A guide assigned to two targets in one pool: this is a real data problem. Ask; never pick one silently.
   - `dose` without `dose_unit`: ask for the unit.
5. **Handle warnings with the scientist.** Missing model metadata cannot be invented. Ask for the values (cell line, timepoint, replicate, sequencing run or GEM well, MOI or dose) or record that they are unknown. If there are no control rows, ask how controls were labelled (non-targeting, safe-targeting, DMSO and so on).
6. **Record provenance for every value you did not copy from the raw file.** Write a sidecar file next to the curated file whose name is the curated file's name without its extension followed by `.fields.json`, with this shape (or add a `<field>_provenance` column for row-level differences):

   ```json
   {"schema_version": 2, "fields": {"timepoint": {"status": "curated", "source": "Methods, Figure 1b", "note": "7 days after transduction"}}}
   ```

   Status is one of `read` (copied from the file), `inferred` (derived from a column whose meaning you interpreted), `curated` (from the paper or another primary source; give the source), `guessed` (anything not confirmed from a primary source), `missing` or `not_applicable`. Validate again and check that `field_provenance` in the report says what you meant.
7. **Finish** with: the path of the curated file, the final validation verdict, the warnings that remain and why they were accepted, and next steps (the `compare` skill before pooling with other screens, `splice` for benchmark splits, `dub` to export with provenance).

## Rules

- Never fabricate metadata values. If the value is unknown, leave it blank. If the scientist wants a best guess recorded anyway, mark it `guessed` with where it came from, so the comparison and export steps flag it.
- Keep a short changelog of every edit (column renamed, value mapped, row fixed) and show it at the end.

---
name: record
description: Validate a screen design file (CSV or TSV) against the Cassette schema and report problems line by line
argument-hint: <design.csv | design.tsv>
disable-model-invocation: true
---

Validate the perturbation-screen design file the user named (the arguments) with Cassette.

1. If no path was given, look for `.csv`/`.tsv` design files in the working directory. If there is exactly one, use it. Otherwise ask which one to use.
2. Call the `validate_design` tool from the `cassette` MCP server with that path. If the MCP server is unavailable, run `cassette validate --json <path>` instead.
3. Report the result in this order:
   - A one-line verdict: valid or invalid, plus the counts of rows, errors and warnings.
   - **Errors**, grouped by file line (the header is line 1). Give the column and the problem for each, and a concrete fix (for example, "line 5, `moi`: -1 is negative; use the measured MOI, e.g. 0.3").
   - **Warnings**, especially metadata that models need (cell line, timepoint, replicate, sequencing run or GEM well, MOI or dose). Use `missing_model_metadata` to say how many rows are affected.
   - **Provenance.** From `field_provenance`, list every field whose status is `guessed`, `curated` or `inferred`, with its source. Say plainly which values are guesses and need confirming before training or pooling.
   - **Schema version.** If `schema_version` is 1, say the file was read as schema v1 and upgraded in memory, and that the `upgrade_design` tool (or `cassette upgrade`) writes a v2 copy.
   - Info notes, briefly.
4. Do not edit the design file unless the user asks. If they want fixes, suggest the `curate-screen` skill.

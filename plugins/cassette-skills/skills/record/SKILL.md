---
name: record
description: Validate a screen design file (CSV or TSV) with the Cassette command-line tool and report problems line by line
argument-hint: <design.csv | design.tsv>
disable-model-invocation: true
---

Validate the perturbation-screen design file the user named (the arguments they gave) with the Cassette command-line tool.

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
copies, and do not read or judge the design file yourself instead. Once the tool is installed, they can run this again.

## Steps

1. If no path was given, look for `.csv` and `.tsv` files in the working directory. If exactly one looks like a design file, use it. Otherwise ask which one.
2. Run the validator with JSON output:

   ```bash
   cassette validate --json <path>
   ```

   The exit status is 1 when the file has errors, and the report is still printed on standard output, so read it anyway. Several paths give a list of reports.
3. Report the result in this order:
   - A one-line verdict (`ok`), with `n_rows`, `n_errors` and `n_warnings`.
   - **Errors**: the entries of `issues` whose `level` is `error`, grouped by `line` (the header is line 1). Give the `column` and the `message` for each, and a concrete fix (for example, "line 5, `moi`: -1 is negative; use the measured MOI, such as 0.3").
   - **Warnings**: the entries with `level` of `warning`, especially metadata that models need (cell line, timepoint, replicate, sequencing run or GEM well, MOI or dose). Use `missing_model_metadata`, which maps each field to the number of rows missing it.
   - **Provenance**: from `field_provenance`, list every field whose status is `guessed`, `curated` or `inferred`, with its source. Say plainly which values are guesses and need confirming before training or pooling.
   - **Schema version**: if `schema_version` is 1, say that the file was read as schema v1 and upgraded in memory (`upgraded_to`), and that the upgrade command writes a v2 copy.
   - Info notes, briefly.
4. Do not edit the design file unless the user asks. If they want fixes, suggest the `curate-screen` skill.

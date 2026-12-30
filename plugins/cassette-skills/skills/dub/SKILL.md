---
name: dub
description: Export a copy of a dataset as .h5ad or .parquet with a JSON provenance manifest (inputs, checksums, versions, steps), with the Cassette command-line tool
argument-hint: <input design or .h5ad> <output .h5ad|.parquet> [perturbation|cell_line|donor]
disable-model-invocation: true
---

Export a dataset copy with the Cassette command-line tool, using the arguments the user gave.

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
copies, and do not copy the data by hand instead. Once the tool is installed, they can run this again.

## Steps

1. Parse the input path, the output path (it must end in `.h5ad` or `.parquet`) and an optional holdout (`perturbation`, `cell_line` or `donor`) for adding a `split` column. If the output path is missing, propose the input's name without its extension followed by `.cassette.h5ad`, and confirm it.
2. Do not overwrite an existing output file or manifest without asking. The export refuses to replace an existing output or manifest unless the `--force` option is given; add it only after the user agrees.
3. Run the export:

   ```bash
   cassette export <input> <output> [--split-by <holdout>] [--test <fraction>] [--val <fraction>] [--seed <seed>] --json
   ```

   If the input is a design file that fails validation, the export is refused. Show the errors and suggest the `record` skill.
4. Read the manifest that was written next to the output, whose name is the output's name followed by `.provenance.json`, and report:
   - The output file and its manifest.
   - The output's SHA-256 (the entry in `outputs`).
   - The `transformations` recorded, including `upgrade_schema` when a v1 design was upgraded in memory, and for a split the holdout, seed and `leakage_check`.
   - Field provenance: list the fields in `field_provenance` whose status is `guessed`, with their sources. These travel with the file.
   - What the file contains: `.h5ad` from AnnData keeps the full object; `.parquet` holds the cell or row metadata table only.
   - That the `rewind` skill can trace it back later.

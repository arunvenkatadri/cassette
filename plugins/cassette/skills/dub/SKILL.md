---
name: dub
description: Export a copy of a dataset as .h5ad or .parquet with a JSON provenance manifest (inputs, checksums, versions, steps)
argument-hint: <input design or .h5ad> <output .h5ad|.parquet> [perturbation|cell_line|donor]
disable-model-invocation: true
---

Export a dataset copy with Cassette, using the arguments the user gave.

1. Parse the input path, the output path (must end in `.h5ad` or `.parquet`) and an optional holdout (`perturbation`, `cell_line` or `donor`) for adding a `split` column. If the output path is missing, propose `<input stem>.cassette.h5ad` and confirm.
2. Do not overwrite an existing output file without asking. `export` refuses to replace an existing output or manifest unless `overwrite` is true (`--force` on the command line); pass it only after the user agrees.
3. Call the `export` tool from the `cassette` MCP server (`input_path`, `output_path`, optional `holdout_by`). If the MCP server is unavailable, run `cassette export <input> <output> [--split-by <holdout>] --json`.
4. Report:
   - The output file and its manifest (`<output>.provenance.json`).
   - The output's SHA-256.
   - The transformations recorded (including `upgrade_schema` when a v1 design was upgraded in memory).
   - Field provenance: list `guessed_fields` from the manifest, with sources. These travel with the file.
   - What the file contains: `.h5ad` from AnnData keeps the full object; `.parquet` holds the cell/row metadata table only.
   - Mention that the `rewind` skill traces it back later.
5. If the input is a design file that fails validation, the export is refused. Show the errors and suggest the `record` skill.

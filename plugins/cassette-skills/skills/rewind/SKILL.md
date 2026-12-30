---
name: rewind
description: Trace an exported dataset back to its inputs using its provenance manifest, re-checking every checksum, with the Cassette command-line tool
argument-hint: <exported .h5ad | .parquet | .provenance.json>
disable-model-invocation: true
---

Trace the provenance of the file the user named (the arguments they gave) with the Cassette command-line tool.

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
copies, and do not read the manifest by hand instead. Once the tool is installed, they can run this again.

## Steps

1. If no path was given, look for files ending in `.provenance.json` in the working directory and ask which dataset to trace.
2. Run the trace with JSON output. The path may be the exported file or its manifest:

   ```bash
   cassette trace --json <path>
   ```

   The exit status is 1 when a file was changed after export or cannot be found, and the lineage is still printed, so read it anyway.
3. Present the lineage from the newest file to the original inputs:
   - The file, when it was made (`created_at`) and with which software versions (`versions`), and whether its checksum still matches (`output_status`: `verified`, `changed` or `not_found`).
   - Each entry of `transformations` in order, with its key parameters (for splits: the holdout, fractions, seed and `leakage_check`).
   - The `schema_version` and the field provenance: which fields were `guessed`, `curated` or `inferred`, with their sources (`guessed_fields`, `field_provenance`).
   - Each entry of `inputs` with its `sha256` and its `status`. An input that was itself exported has its own lineage in `upstream`; walk it.
4. Call out loudly any file whose status is `changed` (edited after export) or `not_found`. That lineage can no longer be verified.

---
name: rewind
description: Trace an exported dataset back to its inputs using its provenance manifest, re-checking every checksum
argument-hint: <exported .h5ad | .parquet | .provenance.json>
disable-model-invocation: true
---

Trace the provenance of the file the user named (the arguments) with Cassette.

1. If no path was given, look for `*.provenance.json` files in the working directory and ask which dataset to trace.
2. Call the `trace_provenance` tool from the `cassette` MCP server. If the MCP server is unavailable, run `cassette trace --json <path>`.
3. Present the lineage from the newest file to the original inputs:
   - The file, when and by which Cassette/anndata/scanpy versions it was made, and whether its checksum still matches (`verified`, `changed` or `not_found`).
   - Each transformation in order, with its key parameters (for splits: holdout, fractions, seed, leakage check).
   - The schema version and field provenance: which fields were `guessed`, `curated` or `inferred`, with sources (`guessed_fields`, `field_provenance`).
   - Each input with its checksum status. Inputs that were themselves exported have their own lineage (`upstream`); walk it.
4. Call out loudly any file whose status is `changed` (edited after export) or `not_found`. That lineage can no longer be verified.

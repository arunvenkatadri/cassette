---
name: splice
description: Make leakage-safe train/test splits that hold out whole perturbations, cell lines or donors
argument-hint: <design or .h5ad> <perturbation|cell_line|donor> [test_fraction] [val_fraction] [seed]
disable-model-invocation: true
---

Make a leakage-safe split with Cassette, using the arguments the user gave.

1. Parse the arguments: input path, holdout (`perturbation`, `cell_line` or `donor`), and optionally the test fraction (default 0.2), validation fraction (default 0) and seed (default 0). If the holdout is missing, ask what the model must generalise to. Unseen genes means `perturbation`, unseen cellular contexts means `cell_line`, and unseen individuals means `donor`.
2. Call the `make_splits` tool from the `cassette` MCP server. Pass `output_path` next to the input (e.g. `<input stem>.split.<holdout>.csv`) so the assignments are saved. If the MCP server is unavailable, run `cassette split <input> --by <holdout> ... -o <output> --json`.
3. Report:
   - Which groups went to train, val and test, with row/cell counts per split.
   - That the leakage check passed: every group is in exactly one split.
   - Where controls went (to train by default when holding out perturbations).
   - The seed, so the split can be reproduced.
4. If the tool reports an error (missing holdout column, rows without a group, too few groups), explain it and how to fix the data. Never fall back to a random row-level split. For guidance on choosing the holdout, use the `fair-benchmark` skill.

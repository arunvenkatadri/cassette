---
name: splice
description: Make leakage-safe train/test splits that hold out whole perturbations, cell lines or donors, with the Cassette command-line tool
argument-hint: <design or .h5ad> <perturbation|cell_line|donor> [test_fraction] [val_fraction] [seed]
disable-model-invocation: true
---

Make a leakage-safe split with the Cassette command-line tool, using the arguments the user gave.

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
copies, and never fall back to splitting rows at random. Once the tool is installed, they can run this again.

## Steps

1. Parse the arguments: the input path, the holdout (`perturbation`, `cell_line` or `donor`), and optionally the test fraction (default 0.2), the validation fraction (default 0) and the seed (default 0). If the holdout is missing, ask what the model must generalise to. Unseen genes means `perturbation`, unseen cellular contexts means `cell_line`, and unseen individuals means `donor`.
2. Decide where the split file goes. If the user named an output path, use it. Otherwise propose a file next to the input, such as the input's name without its extension followed by `.split.` and the holdout and `.csv`, and get the user's agreement before anything is written. Check that the file does not already exist: the split command replaces an existing file without asking, so if it exists, ask before replacing it. Then run:

   ```bash
   cassette split <input> --by <holdout> --test <fraction> --val <fraction> --seed <seed> -o <output.csv> --json
   ```

3. Read the summary printed on standard output, and then read the file that was written. It has one line per row of the input, with the columns `id` and `split`; the `split` value is `train`, `val` or `test`, and it is empty for control rows when controls were excluded.
4. Report:
   - Which groups went to train, val and test (`groups`), with the number of groups (`n_groups`) and rows (`n_rows`) in each.
   - That the leakage check passed. The command stops with an error if any group lands in more than one split, so a written file means every group is in exactly one split.
   - Where controls went (to train by default when holding out perturbations; the `--controls` option can exclude them).
   - The `seed`, so the split can be reproduced, and the path of the file.
   - Anything in `warnings`.
5. If the command reports an error (a missing holdout column, rows without a group, too few groups), explain it and how to fix the data. Never fall back to a random row-level split. For guidance on choosing the holdout, use the `fair-benchmark` skill.

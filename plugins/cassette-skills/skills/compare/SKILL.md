---
name: compare
description: Write a comparability note for two or more screens (design files or .h5ad) with the Cassette command-line tool, saying what is shared and what differs
argument-hint: <screen1> <screen2> [more screens...]
disable-model-invocation: true
---

Compare the perturbation screens the user named (the arguments they gave) with the Cassette command-line tool.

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
copies, and do not compare the screens by eye instead. Once the tool is installed, they can run this again.

## Steps

1. Two or more paths are needed (design CSV or TSV files, or `.h5ad` files). If fewer were given, ask for the rest.
2. Run the comparison with JSON output (add the `--names` option with one display name per screen if the file names are unclear):

   ```bash
   cassette compare --json <screen1> <screen2> [more screens]
   ```

3. Write the comparability note from the report:
   - **Differs.** For every variable listed in `differ`, find its entry in `variables`, give its `values` per screen and its `note`, and say why the difference matters.
   - **Not recorded.** For every variable in `not_recorded`, say which screens lack it and that it cannot be checked.
   - **Shared.** List the variables in `shared` in one line.
   - **Guesses.** For every variable in `guessed`, say which screen's value is a guess (the screens named there) and its source. A comparison resting on a guess is unverified; say so even when the variable is shared.
   - **Guide-assignment QC.** From `guide_qc`, give the multiplet and unassigned fractions per screen, and name the screens where the entry is null because the data does not record it.
   - **Perturbation overlap.** From `perturbation_overlap`, give `shared_targets` of `union_targets` and the `jaccard` index.
4. Never describe the screens as safe to pool when MOI, donor, cell line or protocol differ or are not recorded. Say what would need to be matched, restricted or modelled as a covariate instead. For the full decision, use the `compare-screens` skill.

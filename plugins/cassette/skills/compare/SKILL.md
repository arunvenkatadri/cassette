---
name: compare
description: Write a comparability note for two or more screens (design files or .h5ad), saying what is shared and what differs
argument-hint: <screen1> <screen2> [more screens...]
disable-model-invocation: true
---

Compare the perturbation screens the user named (the arguments) with Cassette.

1. Two or more paths are needed (design CSV/TSV or `.h5ad`). If fewer were given, ask for the rest.
2. Call the `compare_screens` tool from the `cassette` MCP server with the paths. If the MCP server is unavailable, run `cassette compare --json <paths...>`.
3. Write the comparability note:
   - **Differs.** For every variable in `differ`, give the values per screen and why the difference matters.
   - **Not recorded.** For every variable in `not_recorded`, say which screens lack it and that it cannot be checked.
   - **Shared.** List the shared variables in one line.
   - **Guesses.** For every variable in `guessed`, say which screen's value is a guess and its source. A comparison resting on a guess is unverified; say so even when the variable is shared.
   - **Guide-assignment QC.** From `guide_qc`, give the multiplet / unassigned fractions per screen, and name the screens that do not record it.
   - **Perturbation overlap.** Give the shared and total target genes and the Jaccard index.
4. Never describe the screens as safe to pool when MOI, donor, cell line or protocol differ or are not recorded. Say what would need to be matched, restricted or modelled as a covariate instead. For the full decision, use the `compare-screens` skill.

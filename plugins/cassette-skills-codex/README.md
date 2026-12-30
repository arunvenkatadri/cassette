# Cassette skills: perturbation-screen data curation for Codex

This plugin teaches Codex to check and prepare Perturb-seq and CRISPR screen data with the Cassette command-line tool. It has five skills
that run only when you call them by name, and three that Codex uses when they fit. Together they validate screen design files line by
line, explain what differs between screens before you pool them, make train, validation and test splits that hold out whole
perturbations, cell lines or donors, and export a copy of a dataset with a provenance manifest (inputs, checksums, software versions,
every transformation, and where each metadata value came from).

The plugin is only instructions. It contains no program, no MCP server and no hooks. Codex follows the instructions by running the
`cassette` command in your terminal, so the command-line tool has to be installed on your computer, separately from this plugin. Each skill first
checks that `cassette --version` prints a version line. If it is missing, the skill says so and links to the package's page on PyPI,
<https://pypi.org/project/cassette-bio/> (the package is called `cassette-bio`; it provides the `cassette` command and needs Python 3.11 or
newer), instead of doing anything else. The skills never install anything, and never open or fetch the link themselves. Cassette is open source
(Apache-2.0): <https://github.com/arunvenkatadri/cassette>.

Because the skills run a program and read and write files on your computer, they are meant for Codex running on your own machine (the Codex
app or CLI), not for a chat that has no access to your files.

## Install

Install Cassette skills from the Codex plugin directory once the listing is published; it is not listed yet. The plugin itself needs nothing
else, but its skills need the Cassette command-line tool, which you install yourself; see above.

## What you get

| Skill | What it does |
| --- | --- |
| `$cassette-skills-codex:record <design>` | Validate a screen design file and report problems line by line |
| `$cassette-skills-codex:rewind <file>` | Trace an exported dataset back to its inputs and provenance, re-checking checksums |
| `$cassette-skills-codex:compare <a> <b> ...` | Write a comparability note for two or more screens |
| `$cassette-skills-codex:splice <input> <perturbation\|cell_line\|donor>` | Make leakage-safe train/test splits |
| `$cassette-skills-codex:dub <input> <output>` | Export a copy (`.h5ad` or `.parquet`) with a provenance manifest |

The first five run only when you call them. The other three are `curate-screen` (from a raw design file to a validated one),
`compare-screens` (decides whether screens can be pooled, and never pools silently when MOI, donor, cell line or protocol differ) and
`fair-benchmark` (leakage-safe splits, and why).

## What it does not do

- It does not analyse expression data, call hits, or correct batch effects. It checks metadata and makes splits.
- "Leakage-safe" means whole groups (perturbations, cell lines, donors) are assigned to exactly one split. The check does not know about
  shared batches, paralogs or genes in the same complex that land on opposite sides of a split.
- It does not install anything. Without the command-line tool it cannot do its work.
- It has no tools of its own: it cannot read your files except by running the Cassette command, and it has no account or telemetry.

## What it runs, fetches and touches

**Runs.** The skills tell Codex to run these Cassette subcommands in your terminal: the version check, `validate`, `compare`, `split`,
`export`, `trace`, `schema` and `upgrade`. Whether Codex asks before it runs a command depends on your approval and sandbox settings, so you
can read each one first if you want to.

**Fetches.** Nothing. The plugin makes no network requests and does not download or install anything. The Cassette command-line tool does
not make network requests either when it runs these subcommands.

**Files.** The commands read the paths Codex names. They write only the files the skills have agreed with you first: a split file
(`split -o`), an exported dataset and its manifest (`export`), an upgraded design file (`upgrade`), or a curated design file and its provenance
sidecar written by Codex while curating. `export` and `upgrade` refuse to replace an existing output unless `--force` is given. `split -o`
replaces an existing file without asking, so the skills check for the file and ask you before they run it. The commands run with the
permissions of your user account and Codex's sandbox. The plugin never changes settings, permissions or other plugins.

**Data.** What a command prints is read by Codex as part of your conversation, under the terms of your Codex plan. Do not point it at files
you would not share. See the [privacy notes](https://github.com/arunvenkatadri/cassette/blob/main/plugins/cassette-skills-codex/PRIVACY.md).

## Support

Issues: <https://github.com/arunvenkatadri/cassette/issues>. Licence: Apache-2.0 (`LICENSE` and `NOTICE` in this folder). Terms of use: see
[TERMS.md](https://github.com/arunvenkatadri/cassette/blob/main/plugins/cassette-skills-codex/TERMS.md).

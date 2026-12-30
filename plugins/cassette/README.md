# Cassette: perturbation-screen data curation for Claude

Cassette helps Claude check and prepare Perturb-seq and CRISPR screen data. It validates screen design files line by line,
explains what differs between screens before you pool them, makes train/validation/test splits that hold out whole perturbations,
cell lines or donors, and exports a copy of a dataset with a provenance manifest (inputs, checksums, software versions, every
transformation, and where each metadata value came from). It was built for people who train or evaluate models on screen data and
want an agent to refuse to pool screens silently.

It is open source (Apache-2.0): <https://github.com/arunvenkatadri/cassette>. This folder is the plugin; the project README covers the
command-line tool and the Python package.

## Install

In Claude Code:

```bash
/plugin install cassette --marketplace arunvenkatadri/cassette
```

This is the full plugin: it starts a local MCP server. It needs [uv](https://docs.astral.sh/uv/) on your PATH. The first start downloads
the `cassette-bio` package from PyPI together with its Python dependencies (pandas, scanpy and others), so it can take a
while, and later starts reuse uv's cache. The repository also holds a lighter plugin, `cassette-skills`, with no server; see
[the project README](https://github.com/arunvenkatadri/cassette#claude-code-plugin) for which to pick.

## What you get

Five commands, which run only when you call them by name, and three skills that Claude uses when they fit:

| Command | What it does |
| --- | --- |
| `/cassette:record <design>` | Validate a screen design file and report problems line by line |
| `/cassette:rewind <file>` | Trace an exported dataset back to its inputs and provenance, re-checking checksums |
| `/cassette:compare <a> <b> ...` | Write a comparability note for two or more screens |
| `/cassette:splice <input> <perturbation\|cell_line\|donor>` | Make leakage-safe train/test splits |
| `/cassette:dub <input> <output>` | Export a copy (`.h5ad` or `.parquet`) with a provenance manifest |

Skills: `curate-screen` (from a raw design file to a validated one), `compare-screens` (decides whether screens can be pooled and never
pools silently when MOI, donor, cell line or protocol differ) and `fair-benchmark` (leakage-safe splits and why).

All of them call one local MCP server, `cassette`, with six tools: `validate_design`, `compare_screens`, `make_splits`, `export`,
`trace_provenance` and `upgrade_design`.

## What it does not do

- It does not analyse expression data, call hits, or correct batch effects. It checks metadata and makes splits.
- "Leakage-safe" means whole groups (perturbations, cell lines, donors) are assigned to exactly one split. The check does not know about
  shared batches, paralogs or genes in the same complex that land on opposite sides of a split.
- Inputs are CSV/TSV design files, `.h5ad` files and the other formats scanpy reads (10x `.h5`, loom, mtx, 10x directories).
- The experiment-proposer benchmarks and the `cassette` command-line tool are not part of the server's tools.
- It has no account and no telemetry.

## Network, files and data

**Network.** The MCP server never opens a network connection: it speaks to Claude Code over stdin/stdout, and Cassette's own code
makes no network calls. The only network traffic is `uvx`, when it starts the server for the first time (or after the cache is cleared
or the version changes): it downloads `cassette-bio` and its dependencies from
PyPI (`pypi.org`, `files.pythonhosted.org`). Dependency versions are resolved at that time within the ranges in `pyproject.toml`; they are
not pinned by a lockfile. Claude Code itself talks to Anthropic as usual; whatever a tool returns is shown to Claude like any other tool output.
The project repository also has scripts that download public datasets (scPerturb, Gene Ontology, STRING, Reactome, Complex Portal,
DepMap, GenePT); nothing in the plugin runs them.

**Files, with no sandbox.** The tools read and write local paths that you or Claude name, with the permissions of your user account.
Nothing restricts them to your project folder. Relative paths are resolved against the folder Claude Code was started in. `export` and
`upgrade_design` create new files and refuse to replace an existing output unless `overwrite` is true; the `dub` command is written to
ask you before it passes that. Claude Code asks before it calls an MCP tool unless you allow the tool in your settings, so review the
paths in each call.

**Data.** Cassette reads your design files and datasets on your machine and does not store them anywhere else. Its output is files you
choose to write, plus the text of tool results that Claude sees. There are no credentials and no `userConfig`. See the
[privacy notes](https://github.com/arunvenkatadri/cassette/blob/main/plugins/cassette/PRIVACY.md).

## Which source it runs

The server command is `uvx --from "${CASSETTE_SOURCE:-cassette-bio==0.1.1}" cassette mcp`. Set `CASSETTE_SOURCE`
before starting Claude Code to run a checkout, a wheel or another tag instead. The Codex plugin in `.codex-plugin/` shares the skills and
uses its own launcher (`.codex.mcp.json`), with the same default. This plugin is not listed in the Claude plugin directory, because the
directory accepts local MCP servers only from Verified organisations; see `cassette-skills` for the version that can be.

## Support

Issues: <https://github.com/arunvenkatadri/cassette/issues>. Security reports: see
[SECURITY.md](https://github.com/arunvenkatadri/cassette/blob/main/SECURITY.md). Licence: Apache-2.0 (`LICENSE` and `NOTICE` in this folder).

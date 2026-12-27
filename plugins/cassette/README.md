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
/plugin marketplace add arunvenkatadri/cassette
/plugin install cassette@cassette
```

The plugin needs [uv](https://docs.astral.sh/uv/) on your PATH and a Python from 3.11 to 3.13 that uv can find. The first start
downloads the locked Python packages (52 of them, about 320 MB unpacked, mostly pyarrow, scipy, pandas and numpy) into uv's cache, so it
can take a minute or more; later starts reuse the cache.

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
- Inputs are CSV/TSV design files and `.h5ad` files. Other single-cell formats (10x `.h5`, loom, mtx) are not read by the plugin; convert
  them to `.h5ad` first, or use the command-line tool from the project repository (`pip install` from GitHub, see its README).
- The experiment-proposer benchmarks and the `cassette` command-line tool are not part of this plugin.
- It makes no network requests of its own and has no account or telemetry.

## Network, files and data

**Network.** The MCP server never opens a network connection: it speaks to Claude Code over stdin/stdout, and Cassette's own code
makes no network calls (a search of `cassette/` and `server.py` finds no HTTP client or socket code). The only network traffic is `uv`,
when it starts the server for the first time (or after the cache is cleared): it downloads the packages pinned in `uv.lock` from PyPI (`pypi.org` and `files.pythonhosted.org`), checks their hashes, and runs
nothing else from the internet. The packages are installed from wheels only (`--no-build`), from the lockfile only (`--frozen`).
Claude Code itself talks to Anthropic as usual; whatever a tool returns is shown to Claude like any other tool output.
The project repository also has scripts that download public datasets (scPerturb, Gene Ontology, STRING, Reactome, Complex Portal,
DepMap, GenePT); they are not in this plugin, and nothing in the plugin runs them.

**Files, with no sandbox.** The tools read and write local paths that you or Claude name, with the permissions of your user account.
Nothing restricts them to your project folder. Relative paths are resolved against the folder Claude Code was started in
(`CLAUDE_PROJECT_DIR`). `export` and `upgrade_design` create new files and refuse to replace an existing output unless `overwrite` is
true; the `dub` command is written to ask you before it passes that. Claude Code asks before it calls an MCP tool unless you allow the tool in your settings,
so review the paths in each call.

**Data.** Cassette reads your design files and datasets on your machine and does not store them anywhere else. Its output is files you
choose to write, plus the text of tool results that Claude sees. There are no credentials and no `userConfig`. See the
[privacy notes](https://github.com/arunvenkatadri/cassette/blob/main/plugins/cassette/PRIVACY.md).

## How the server is packaged

Claude Code starts the server with `uv run --frozen ... server.py` inside the plugin folder, using the locked environment in
`pyproject.toml` and `uv.lock`. The server's own source is a copy of `src/cassette` in `cassette/` (generated by
`scripts/build_plugin_bundle.py` in the repository, and checked by a test), because the `cassette-bio` package is not on PyPI yet. The
Python packages come from PyPI wheels pinned by hash in `uv.lock`; nothing is fetched from GitHub when the server starts.

The Codex plugin in `.codex-plugin/` shares the skills and uses its own launcher (`.codex.mcp.json`), which starts the server with `uvx`
from the `v0.1.0` tag of the GitHub repository. That file is for Codex only; Claude Code does not read it.

## Support

Issues: <https://github.com/arunvenkatadri/cassette/issues>. Security reports: see
[SECURITY.md](https://github.com/arunvenkatadri/cassette/blob/main/SECURITY.md). Licence: Apache-2.0 (`LICENSE` and `NOTICE` in this folder).

# Changelog

All notable changes to Cassette are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions before 1.0 may change the API and the design schema; schema changes come with an upgrade step (see "Design schema" in
[AGENTS.md](AGENTS.md)).

## Unreleased

- Claude Code plugin reworked to meet the packaging rules of the Claude plugin directory: it now runs a vendored copy of the core modules from
  a committed `uv.lock` (`uv run --frozen ...`) instead of `uvx --from git+...`; it ships its own README, LICENSE, NOTICE, privacy notes and
  an icon, and declares its network hosts. The plugin reads `.h5ad` and design files only (scanpy is not bundled). `CASSETTE_SOURCE` now applies to
  the Codex plugin only. `scripts/build_plugin_bundle.py` regenerates the copy. See [docs/directory-submission.md](docs/directory-submission.md).
- Manifests record the `cassette-bio` version when the package is not installed (the plugin copy).

## 0.1.0 (2026-12-27)

First public release. Install it from GitHub (`pip install "git+https://github.com/arunvenkatadri/cassette@v0.1.0"`); it is not on PyPI yet.

- Design schema v2 (dual guides, target lists, elements, GEM wells, per-field provenance); v1 files still load and `cassette upgrade`
  writes a v2 copy.
- Validator, comparability notes, leakage-safe splits (whole perturbations, cell lines or donors held out), export with a provenance
  manifest, `cassette trace`, MCP server (`cassette mcp`).
- Claude Code and Codex plugin (`plugins/cassette/`) with the tape-named commands `record`, `rewind`, `compare`, `splice`, `dub` and
  three skills.
- `cassette propose`: retrospective experiment-proposer benchmarks (Norman 2019 pairs; Replogle 2022 genes without and with public
  prior knowledge) and a replay harness for your own proposer. Results, negative ones included, in
  [docs/proposer-findings.md](docs/proposer-findings.md).
- `cassette upgrade` and `cassette export` refuse to overwrite an existing output (or sidecar/manifest) unless `--force` is given
  (`overwrite=True` in Python and the MCP tools). `cassette-mcp --help` and `--version` print and exit instead of starting the server.
- Public project files: `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), `SECURITY.md`, GitHub Actions CI, issue and pull-request templates.
- `docs/data-sources.md`: citations and licence statements checked against their primary sources.

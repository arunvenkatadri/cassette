# Changelog

All notable changes to Cassette are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions before 1.0 may change the API and the design schema; schema changes come with an upgrade step (see "Design schema" in
[AGENTS.md](AGENTS.md)).

## 0.1.1 (unreleased)

- `cassette-bio` is on PyPI (0.1.0 was uploaded from the `v0.1.0` tag). The README, the MCP examples and the full plugin now install from PyPI
  instead of the GitHub tag: `pip install cassette-bio`, `uvx --from cassette-bio cassette ...`, and the plugin launcher defaults to
  `cassette-bio==<version>` (still overridden by `CASSETTE_SOURCE`). The README of 0.1.0 on PyPI still says "not on PyPI yet"; this release fixes that page.
- New plugin `cassette-skills` (`plugins/cassette-skills/`): the five commands and three skills with no MCP server, driving the `cassette`
  command line. It is written to pass the Claude plugin directory for an organisation that is not Verified (the directory accepts local MCP
  servers, scripts and package files only from Verified organisations). Each skill checks that `cassette` is installed and otherwise
  links to the PyPI page. The marketplace now lists both plugins. `scripts/check_directory_bundle.py` checks the folder against the directory's rules.
- Plugin README, PRIVACY notes and listing fields (documentation, support and privacy URLs, network hosts) for the full plugin, and an original
  placeholder icon for the skills plugin.
- `docs/directory-submission.md`: the portal's actual rules, listing text and the steps for the owner. `design/icons/` holds four icon candidates.

## 0.1.0 (2026-12-27)

First public release. At the time it was installed from GitHub (`pip install "git+https://github.com/arunvenkatadri/cassette@v0.1.0"`); it was uploaded to PyPI as `cassette-bio` afterwards.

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

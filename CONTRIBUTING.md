# Contributing

Cassette is early (0.1.x): the API and the design schema may change. Issues and pull requests are welcome.

```bash
uv sync               # dev environment in .venv
uv run pytest         # full suite, about 2.5 minutes; synthetic fixtures only, nothing is downloaded
uv run cassette --help
```

- Run `uv run pytest` before you open a pull request. `tests/test_plugin.py` also starts the plugin MCP configs with `uv`/`uvx` and, when the
  `claude` and `codex` CLIs are installed, checks them as well (it uses a temporary `CODEX_HOME`). Without those CLIs those tests skip.
- Design schema: it is versioned (`SCHEMA_VERSION` in `src/cassette/schema.py`). Change it only in a backward-compatible way, or bump the
  version and add an upgrade step so that old files keep loading. A new field needs a provenance default in `validate._field_provenance`
  if "blank = missing" is wrong for it.
- Plugins (`plugins/`): `cassette` (skills plus the MCP server; Claude Code and Codex share one directory and one set of skills) and
  `cassette-skills` (skills only, for the Claude plugin directory). The rules (no tool-specific placeholders in skills, identical metadata in
  both manifests, two MCP configs, what the skills-only folder may contain) are in [AGENTS.md](AGENTS.md).
- Benchmarks: the protocol of a reported benchmark is fixed in code before the reported run. Do not tune it afterwards; add new
  variants and mark them as post-hoc, as `results/propose/README.md` does.
- New MCP tool: list it in the README table.
- Data: do not commit downloaded datasets or knowledge sources (`data/` is git-ignored). Add new sources to
  `scripts/fetch_knowledge_sources.py` with their licence and checksum, and to [docs/data-sources.md](docs/data-sources.md).

By contributing you agree that your contribution is licensed under the Apache License 2.0, as the rest of the project is.

## Releasing (maintainers)

1. Bump `version` in `pyproject.toml`, the three `plugin.json` files (`plugins/cassette/.claude-plugin`, `plugins/cassette/.codex-plugin`,
   `plugins/cassette-skills/.claude-plugin`), both marketplace entries, the pin `cassette-bio==<version>` in `plugins/cassette/.mcp.json` and
   `plugins/cassette/.codex.mcp.json` and in the README, run `uv lock`, and date the CHANGELOG entry. Tests check that the plugin configs
   and the package version agree.
2. When CI is green on `main`, tag it (`git tag -a v<version>`), push the tag and create a GitHub release with the built wheel and sdist.
   The plugin pins `cassette-bio==<version>`, so do step 3 right after: until the version is on PyPI the full plugin cannot start.
3. PyPI: `.github/workflows/publish.yml` publishes with trusted publishing (no token). Run it by hand from the Actions tab with the tag as
   input; it needs approval on the `pypi` environment. The trusted publisher on PyPI is set up for project `cassette-bio`, owner
   `arunvenkatadri`, repository `cassette`, workflow `publish.yml`, environment `pypi`. PyPI shows the README of each release, so a README
   fix needs a new version.

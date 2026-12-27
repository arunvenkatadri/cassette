# Contributing

Cassette is early (0.1.0): the API and the design schema may change. Issues and pull requests are welcome.

```bash
uv sync               # dev environment in .venv
uv run pytest         # full suite, about 2.5 minutes; synthetic fixtures only, nothing is downloaded
uv run cassette --help
```

- Run `uv run pytest` before you open a pull request. `tests/test_plugin.py` also starts the plugin MCP configs with `uvx` and, when the
  `claude` and `codex` CLIs are installed, checks them as well (it uses a temporary `CODEX_HOME`). Without those CLIs those tests skip.
- Design schema: it is versioned (`SCHEMA_VERSION` in `src/cassette/schema.py`). Change it only in a backward-compatible way, or bump the
  version and add an upgrade step so that old files keep loading. A new field needs a provenance default in `validate._field_provenance`
  if "blank = missing" is wrong for it.
- Plugin (`plugins/cassette/`): Claude Code and Codex share one directory and one set of skills. The rules (no tool-specific
  placeholders in skills, identical metadata in both manifests, two MCP configs) are in [AGENTS.md](AGENTS.md).
- Benchmarks: the protocol of a reported benchmark is fixed in code before the reported run. Do not tune it afterwards; add new
  variants and mark them as post-hoc, as `results/propose/README.md` does.
- New MCP tool: list it in the README table.
- Data: do not commit downloaded datasets or knowledge sources (`data/` is git-ignored). Add new sources to
  `scripts/fetch_knowledge_sources.py` with their licence and checksum, and to [docs/data-sources.md](docs/data-sources.md).

By contributing you agree that your contribution is licensed under the Apache License 2.0, as the rest of the project is.

## Releasing (maintainers)

1. Bump `version` in `pyproject.toml` and both `plugin.json` files and the marketplace entry, the `@v<version>` tag in
   `plugins/cassette/.mcp.json`, `plugins/cassette/.codex.mcp.json` and the README install lines, and date the CHANGELOG entry. A test
   checks that the plugin configs and the package version agree.
2. When CI is green on `main`, tag it (`git tag -a v<version>`), push the tag and create a GitHub release with the built wheel and sdist.
3. PyPI: `.github/workflows/publish.yml` publishes with trusted publishing (no token). Run it by hand from the Actions tab with the tag as
   input; it needs approval on the `pypi` environment. One-time setup on PyPI, under "Publishing" (a pending publisher until the project
   exists): project `cassette-bio`, owner `arunvenkatadri`, repository `cassette`, workflow `publish.yml`, environment `pypi`.
4. After the first upload, change the install lines, the plugin default source and the README note from the GitHub tag to
   `cassette-bio`.

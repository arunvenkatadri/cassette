# AGENTS.md

Instructions for coding agents (Codex, Claude Code and others) working in this repository.

## Project

Cassette (distribution `cassette-bio`, not yet on PyPI; imported as `cassette`) curates perturbation-screen data: it validates
design files, compares screens, makes leakage-safe splits and exports files with provenance. The code is
in `src/cassette/`. The project name is defined only in `src/cassette/_name.py`.

## Design schema

The design schema is versioned (`SCHEMA_VERSION` in `src/cassette/schema.py`, currently 2). Files without
a `schema_version` column are v1 and must keep loading: `upgrade_table` upgrades them in memory and
`cassette upgrade` writes a v2 copy. If you change the schema in an incompatible way, bump the version
and add an upgrade step rather than breaking old files. Every field carries provenance (`FieldStatus`);
a new field needs a provenance default in `validate._field_provenance` if "blank = missing" is wrong for it.

## Commands

```bash
uv sync               # dev environment in .venv
uv run pytest         # full suite; it uses only synthetic fixtures and downloads nothing
uv run cassette --help
```

Run `uv run pytest` before you commit. `tests/test_plugin.py` also starts both plugin MCP configs
(the Claude one with `uv run`, the Codex one with `uvx`). When the `claude` and `codex` CLIs are installed, it checks them as well, using a temporary
`CODEX_HOME`.

## Agent plugin (`plugins/cassette/`)

Claude Code and Codex share one plugin directory. Do not fork it.

- `skills/*/SKILL.md` is the single source for both tools' skills, including the five tape-named
  commands (`record`, `rewind`, `compare`, `splice`, `dub`). These must work in both tools, so:
  - Do not use `$ARGUMENTS` or other tool-specific placeholders. Write "the arguments the user gave".
    Claude Code appends the arguments when the placeholder is absent.
  - Refer to other skills by bare name, such as "the `rewind` skill", not as `/cassette:rewind`.
  - A command-style skill needs both `disable-model-invocation: true` in its frontmatter (Claude Code)
    and `agents/openai.yaml` with `policy.allow_implicit_invocation: false` (Codex).
- The manifests are `.claude-plugin/plugin.json` (Claude Code) and `.codex-plugin/plugin.json` (Codex).
  Keep `name`, `version`, `description`, `license`, `keywords`, `homepage` and `repository` identical in both; a test enforces this, and also
  that the marketplace entry and `[project.urls]` in `pyproject.toml` give the same URLs.
- There are two MCP configs, and they launch the server differently on purpose:
  - `.mcp.json` (Claude Code) runs the **vendored, locked bundle**: `uv run --frozen ... ${CLAUDE_PLUGIN_ROOT}/server.py`, in the exact
    form and option order the Claude plugin directory requires (its pre-submission checklist blocks `uvx` and unpinned launchers).
    `plugins/cassette/cassette/` is a generated copy of the core modules of `src/cassette/` (no `cli.py`, no `propose/`), made by
    `python scripts/build_plugin_bundle.py`; never edit it by hand. A test (`--check`) fails when it is stale. Run the script after changing
    any bundled module, and again when you bump the version. `plugins/cassette/pyproject.toml` lists its dependencies (a subset of the
    package's; scanpy is left out so `uv.lock` stays under the directory's 256 KiB-per-file limit). After changing it, run `uv lock` in
    `plugins/cassette/` and commit `uv.lock`. Do not add `[build-system]`, `[tool]`, `dynamic`, URL or path dependencies, `.python-version`,
    `uv.toml`, an `env` block in `.mcp.json`, or a file over 256 KiB (images aside); tests check these. `${CLAUDE_PLUGIN_ROOT}` is the only variable
    that may appear in the command, so this config has no `CASSETTE_SOURCE` override.
  - `.codex.mcp.json` (Codex) uses `sh -c`, because Codex does not expand variables in args. It runs
    `uvx --from "${CASSETTE_SOURCE:-git+https://github.com/arunvenkatadri/cassette@v<version>}" cassette mcp` and passes
    `CASSETTE_SOURCE` through `env_vars`. Its default is the GitHub repository pinned to the release tag, because the package is not on
    PyPI yet; a test checks that the tag is `v` + the package version. Once `cassette-bio` is on PyPI, switch it to `cassette-bio==<version>`.
- The marketplace is `.claude-plugin/marketplace.json` at the repo root. Codex reads this file too.
- If you add an MCP tool, list it in the README table. Skills may refer only to tools that exist;
  `test_referenced_tools_exist` enforces this.

## Using Cassette from Codex in another project

Install the plugin (see the README, "Codex plugin"). To have Codex reach for Cassette without being
asked, add this to that project's `AGENTS.md`:

```markdown
## Perturbation-screen data
- Validate screen design files with the cassette MCP tool `validate_design` before using them.
- Before pooling or comparing screens, run `compare_screens` and show every difference; never pool silently
  when MOI, donor, cell line or protocol differ.
- For model training or evaluation, split with `make_splits` (whole perturbations, cell lines or donors held
  out), never a random cell-level split.
- Export curated data with `export` so a provenance manifest is written.
- Record where each metadata value came from (`read`, `inferred`, `curated`, `guessed`, `missing`) in a
  `<design>.fields.json` sidecar or `<field>_provenance` columns; never present a guessed value as fact.
```

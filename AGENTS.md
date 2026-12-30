# AGENTS.md

Instructions for coding agents (Codex, Claude Code and others) working in this repository.

## Project

Cassette (distribution `cassette-bio` on PyPI; imported as `cassette`) curates perturbation-screen data: it validates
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

## Agent plugins (`plugins/`)

There are two plugins listed in the marketplace at `.claude-plugin/marketplace.json` (Codex reads this file too):

- `plugins/cassette/` is the **full plugin** with the local MCP server, shared by Claude Code and Codex. Do not fork it.
- `plugins/cassette-skills/` is the **skills-only plugin**, written for the Claude plugin directory. The directory accepts local MCP
  servers, scripts and package files only from Verified organisations, so this folder may contain nothing but Markdown skills,
  `.claude-plugin/plugin.json` (allowed fields only), the icon at `.claude-plugin/icon.png`, README, PRIVACY, LICENSE and NOTICE.
  No `.mcp.json`, no code, no lock or package files, no `AGENTS.md` or `CLAUDE.md`, no `@` and no `!` shell lines in any text. Its
  skills drive the `cassette` command line and each begins by checking `cassette --version` and, if it is missing, linking to
  https://pypi.org/project/cassette-bio/ rather than shipping install commands. `python scripts/check_directory_bundle.py plugins/cassette-skills` checks
  these rules (the tests run it); the rules and their source are in [docs/directory-submission.md](docs/directory-submission.md).
  If you add or rename a CLI option that a skill names, `test_skills_name_only_cli_commands_and_options_that_exist` will tell you.

There is also a third folder, **not** in that marketplace:

- `plugins/cassette-skills-codex/` is the **Codex edition** of the skills-only plugin, for OpenAI's plugin directory (ZIP upload in its portal). It
  uses OpenAI's portable manifest (`plugin.json` at the root, settings under `extensions.com.openai`) and must hold no MCP server, scripts or package
  files. Its skill text is the text of `plugins/cassette-skills/skills/*/SKILL.md` with only the front matter changed (`name` and `description`), and
  a test fails when the two drift, so edit the Claude edition's skill and copy the body across. Do not add a `.agents/plugins/marketplace.json` at the
  repository root: Codex prefers it over `.claude-plugin/marketplace.json` and would stop offering the other two plugins. `python scripts/check_codex_bundle.py plugins/cassette-skills-codex`
  checks the folder against OpenAI's rules (`--zip out.zip` also writes the ZIP the portal takes); CI runs it. When you bump the version, bump its `plugin.json` too.
  The rules and their sources are in Part 2 of [docs/directory-submission.md](docs/directory-submission.md).

Rules for the full plugin:

- `skills/*/SKILL.md` is the single source for both tools' skills, including the five tape-named
  commands (`record`, `rewind`, `compare`, `splice`, `dub`). These must work in both tools, so:
  - Do not use `$ARGUMENTS` or other tool-specific placeholders. Write "the arguments the user gave".
    Claude Code appends the arguments when the placeholder is absent.
  - Refer to other skills by bare name, such as "the `rewind` skill", not as `/cassette:rewind`.
  - A command-style skill needs both `disable-model-invocation: true` in its frontmatter (Claude Code)
    and `agents/openai.yaml` with `policy.allow_implicit_invocation: false` (Codex).
- The manifests are `.claude-plugin/plugin.json` (Claude Code) and `.codex-plugin/plugin.json` (Codex).
  Keep `name`, `version`, `description`, `license`, `keywords`, `homepage` and `repository` identical in both; a test enforces this, and also
  that the marketplace entries and `[project.urls]` in `pyproject.toml` give the same URLs, and that every plugin version equals the package version.
- There are two MCP configs. Both launch the same `cassette mcp` server from PyPI, pinned to the package version, with `CASSETTE_SOURCE` as an override:
  - `.mcp.json` (Claude Code) expands `${CASSETTE_SOURCE:-cassette-bio==<version>}` itself.
  - `.codex.mcp.json` (Codex) uses `sh -c`, because Codex does not expand variables in args. It also
    passes `CASSETTE_SOURCE` through `env_vars`.
  - A test checks that both defaults are `cassette-bio==` + the package version. When you bump the version, bump both configs, the README
    lines that show the pin, and the version in all three manifests and both marketplace entries.
  - This launch (`uvx`, unlocked dependencies) cannot be listed in the Claude plugin directory. A launch that could be (vendored code
    plus a committed `uv.lock`, run with `uv run --frozen`) is in git history at commit b9a34b7; the directory still accepts it only from a
    Verified organisation.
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

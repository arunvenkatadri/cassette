# Changelog

All notable changes to Cassette are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions before 1.0 may change the API and the design schema; schema changes come with an upgrade step (see "Design schema" in
[AGENTS.md](AGENTS.md)).

## Unreleased

- Codex edition published. The skills-only edition (`plugins/cassette-skills-codex`) is now listed in OpenAI's plugin directory (2026-12-30, as Cassette Screen
  Curation: https://chatgpt.com/plugins/plugins_6b355f5d23948191bdb1fb42bd52c5a6). The README now gives that listing as the first, recommended way to get the skills in Codex,
  says plainly that it is the skills-only edition and that the `cassette` command-line tool must be installed separately from PyPI (`cassette-bio`), and keeps
  the install from GitHub as the alternative for the full plugin with its local MCP server. `docs/directory-submission.md` Part 2 records the publication.
  Documentation only: no plugin file, skill or version changed.
- Codex edition: terms of use. The OpenAI portal answered "Terms of service URL is required" for the first ZIP, although the documentation calls it optional
  for a skills-only plugin. `plugins/cassette-skills-codex/TERMS.md` is a short plain page (free open-source instructions, Apache-2.0, provided as is, no
  service, no account, nothing collected, user responsible for their files, best-effort support through GitHub issues), `interface.termsOfServiceURL` points at it on
  `main`, and the Codex checker and tests require both. The guide in `docs/directory-submission.md` is corrected. No version change.
- New plugin folder `plugins/cassette-skills-codex/`: a skills-only Codex edition of Cassette for OpenAI's plugin directory (shared by ChatGPT and
  Codex). It uses OpenAI's portable manifest (`plugin.json` with `extensions.com.openai`), the eight skills of `cassette-skills` with Codex front
  matter and `agents/openai.yaml` (the five commands run only when called by name), the owner's icon, a README and a privacy note. It holds no MCP
  server, no scripts and no package files, and it declares `requires_local_executor` because every skill runs the `cassette` program. Nothing has been
  submitted; the folder is not in the repository's marketplace (a `.agents/plugins/marketplace.json` would hide the other two plugins from Codex).
- `scripts/check_codex_bundle.py` checks that folder against OpenAI's published submission rules (manifest, listing limits, skills, `agents/openai.yaml`,
  images, archive paths) and the project's own no-server, no-script, no-package-file rules, and with `--zip` writes the ZIP the portal takes. A new `bundles` CI job runs it, and the
  Claude checker, on every push. `tests/test_codex_plugin.py` covers it and installs the edition into a throwaway Codex home.
- The Codex edition carries the Claude directory review fixes (pull request 3): its skills are the updated skills of `cassette-skills`, each requiring
  `cassette --version` to print a line that starts with "cassette" and otherwise stopping with only the PyPI link; they never install, open or fetch
  anything, and `splice`, `fair-benchmark` and `curate-screen` agree output paths with the user and check they do not exist first. Its README has no install
  instruction for the agent, no pointer to another plugin, and says which files are written. The Codex checker and tests enforce all of it.
- CONTRIBUTING: pull request branches are named `pr/<topic>`; the pre-push guard is a local hook, not part of the repository.
- `docs/directory-submission.md` is now in two parts. Part 2 gives what OpenAI's documentation says (read 2026-12-30), including the open question
  about a skills-only plugin that needs local execution, the listing text, answers to the form's questions and the steps for the owner.

## 0.1.1 (2026-12-30)

- `cassette-bio` is on PyPI (0.1.0 was uploaded from the `v0.1.0` tag). The README, the MCP examples and the full plugin now install from PyPI
  instead of the GitHub tag: `pip install cassette-bio`, `uvx --from cassette-bio cassette ...`, and the plugin launcher defaults to
  `cassette-bio==<version>` (still overridden by `CASSETTE_SOURCE`). The README of 0.1.0 on PyPI still says "not on PyPI yet"; this release fixes that page.
- New plugin `cassette-skills` (`plugins/cassette-skills/`): the five commands and three skills with no MCP server, driving the `cassette`
  command line. It is written to pass the Claude plugin directory for an organisation that is not Verified (the directory accepts local MCP
  servers, scripts and package files only from Verified organisations). Each skill checks that `cassette` is installed and otherwise
  links to the PyPI page. The marketplace now lists both plugins. `scripts/check_directory_bundle.py` checks the folder against the directory's rules.
- Plugin README, PRIVACY notes and listing fields (documentation, support and privacy URLs, network hosts) for the full plugin, and the project icon
  in both plugins.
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

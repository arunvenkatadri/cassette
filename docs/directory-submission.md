# Claude plugin directory: submission material

Draft material for submitting `plugins/cassette` to the [Claude plugin directory](https://claude.com/docs/directory/publish.md).
It was prepared against the directory's rules as published on 2026-12-27 (sources at the end). Nothing has been submitted. Anthropic can
change the rules, so re-read the checklist before you submit.

## 1. How the plugin meets the rules

Result key: **pass** (checked here, by `claude plugin validate --profile directory --strict` or by a test in `tests/test_plugin.py`),
**cannot verify** (only the portal, the security scan or a reviewer can tell). Quoted text is from the
[pre-submission checklist](https://claude.com/docs/plugins/pre-submission-checklist.md) unless stated.

| Rule (result if broken) | State | What we did |
| --- | --- | --- |
| "Submit a folder that contains `.claude-plugin/plugin.json`" (Blocks) | pass | `plugins/cassette/`; plugin path in the portal is `plugins/cassette` |
| "Submit one plugin at a time" (Blocks) | pass | The marketplace lists one plugin |
| "Keep every file that a hook, an MCP server command, or a script uses inside the plugin folder" (Blocks) | pass | `server.py`, `cassette/`, `pyproject.toml`, `uv.lock` are in the folder; no path climbs out |
| "Commit regular files ... not symbolic links, Git submodules, or Git LFS pointer files" (Blocks) | pass | Test `test_bundle_has_no_stray_environment_or_build_files` |
| No `.DS_Store` etc. (Blocks) | pass | Same test |
| "Keep `export-ignore` ... out of every `.gitattributes`" (validation stops) | pass | The repository has no `.gitattributes` |
| "Keep the repository under 50 MiB as GitHub archives it and ... fewer than 10,000 files ... every file in the plugin folder under 5 MiB" (stops) | pass | Archive of `main`: about 6.5 MB, 145 tracked files; largest plugin file 241 KiB |
| `name`: lowercase letters, digits, hyphens (Blocks/Warning) | pass | `cassette` |
| "Choose a name that no other organization's plugin uses" (Blocks if taken) | **cannot verify** | The portal's Validate is the only check ("Name is taken"). If taken, rename in `plugin.json`, the marketplace entry and the Codex manifest (a test keeps them equal) |
| "Choose a name ... that can't be mistaken for an existing plugin, publisher, connector, or well-known brand" (held) | cannot verify | `author.name` is "Cassette contributors"; set it to the owner's real publisher name if wanted (change both manifests) |
| "Set `description`, `author`, and `version`" (Warning) | pass | All three set |
| "README of at least 40 words in the plugin folder ... words inside code blocks don't count" (Blocks) | pass | `plugins/cassette/README.md`, about 900 words; test counts prose only |
| "`LICENSE` file in the plugin folder, or `license` in `plugin.json`" (Blocks) | pass | Both: `LICENSE` (Apache-2.0, identical to the repository's) and `"license": "Apache-2.0"`; `NOTICE` too |
| "Keep every file that isn't an image or font under 256 KiB" (held) | pass | Largest is `uv.lock`, 247,029 bytes (241.2 KiB of 256). Only about 15 KiB of room: see the trade-offs |
| "512 files or fewer" (held) | pass | 37 files |
| "Include only text files ... complete PNG ... Any other binary file ... is held" (held) | pass | 36 text files and one PNG (`assets/icon.png`, 31,195 bytes) |
| "Declare each MCP server with `command` and `args` or with `url`" (held) | pass | `.mcp.json`: `uv` and plain arguments |
| "Pin every package that a launcher runs ... Start Python code with `uv run` from a lockfile, not with a PyPI version such as `uvx <package>==1.2.3`" (Blocks) | pass | `uv run` from `uv.lock`; the earlier `uvx --from git+...@v0.1.0` would have blocked ("Can't confirm which Python code runs") |
| Python lockfile: no `[build-system]`, `[tool]`, `dynamic`, URL or path dependencies; "a `uv.lock` that has a wheel from PyPI for each package"; no `# /// script`; no `.python-version`, `.venv`, `requirements.txt`, `setup.py`, `Dockerfile` | pass | `plugins/cassette/pyproject.toml` and `uv.lock` (64 packages, all with wheels on `files.pythonhosted.org`). Tests: `test_bundle_pyproject_follows_lockfile_rules`, `test_bundle_lockfile_uses_only_pypi_wheels`, `test_bundle_has_no_stray_environment_or_build_files` |
| `.mcp.json` entry: the canonical `uv run --directory ... --project ... --frozen --isolated --no-dev --no-build --no-config --no-python-downloads ${CLAUDE_PLUGIN_ROOT}/server.py`, "options in this order" | pass | Identical; test `test_bundle_mcp_config_is_the_canonical_locked_launch` |
| "keep `PATH` and variables that start with `NODE_`, `NPM_CONFIG_`, `BUN_`, `UV_`, or `PYTHON` out of the server's `env`" (Blocks) | pass | The server has no `env` |
| No `.npmrc`, `bunfig.toml`, `uv.toml` (Blocks with a launcher) | pass | None present |
| "In the command ... write each path in full from `${CLAUDE_PLUGIN_ROOT}`, with no other variable ... or inline program" (Blocks) | pass | Only `${CLAUDE_PLUGIN_ROOT}` |
| "Start each local MCP server by running a file in the plugin with plain arguments" (held) | pass | Runs `server.py` |
| Even a compliant `uv run --frozen` is "still held, because the package's own dependencies resolve at install time. The finding is **Runs a pinned npx or uvx package**"; a non-shell file run by a server is held as "**Scripts the validator couldn't follow**" | **expect a reviewer hold** | Unavoidable for any Python server; a hold "isn't a rejection" but the first version waits for a person |
| "If your organization has Verified status, a plugin can run packages from npm or PyPI" (section on pinning) | **cannot verify** | The page does not say what happens for an organization without Verified status. The portal's Validate will show it. Verified status is requested in the portal (Help and appeals, Request verified) and needs a paid plan and a proven domain |
| "Keep real credentials out of every file"; sensitive values through `userConfig` (Blocks) | pass | No credentials, no `userConfig`; no environment variable is read and sent anywhere |
| "Describe in the README everything the plugin runs, sends, or fetches"; "Commit readable source instead of compiled, packed, or minified code" (scan) | pass, scan result cannot be verified | README "Network, files and data" and `PRIVACY.md`; `network.hosts` lists `pypi.org` and `files.pythonhosted.org`; all Python is readable source |
| "A first submission that fails the security scan is rejected" | cannot verify | The scan runs only after submission; categories include "Sends data to an undisclosed destination". Nothing in the plugin sends data anywhere |
| Icon (listing field `icon`): square PNG or JPEG, 512 to 2048 px, under 2 MB; SVG and WebP not accepted ([publish docs](https://claude.com/docs/directory/publish.md)) | pass | `assets/icon.png`, 1024 x 1024 PNG, original artwork (`scripts/make_plugin_icon.py`). Only used if saved the first time you submit |
| Listing URLs (`documentationUrl`, `supportUrl`, `privacyPolicyUrl`) are https and set in `plugin.json` | pass | Set; they point at the GitHub repository (README, issues, PRIVACY.md) |
| `claude plugin validate ./plugins/cassette --profile directory --strict`, and `claude plugin validate .` for the marketplace | pass | Both print "Validation passed" (Claude Code 2.1.346); `tests/test_plugin.py` runs them |
| Local MCP servers run only in Claude Code and Cowork on a computer ([platform support](https://claude.com/docs/plugins/platform-support.md)) | note | Say so in the listing: Claude chat and Cowork in the cloud do not run this server |

### Where the first summary of the rules was wrong or incomplete

| Summary said | The published rules say |
| --- | --- |
| uvx / unpinned launchers are rejected | Correct. `uvx <package>==1.2.3` is also Blocked: Python must start with `uv run` from a lockfile |
| `uv run --frozen/--locked` with a committed `uv.lock` and `--directory ${CLAUDE_PLUGIN_ROOT}` is enough | Not enough on its own: the options must be exactly the canonical set in the given order (`--project`, `--isolated`, `--no-dev`, `--no-build`, `--no-config`, `--no-python-downloads`), the lock needs a PyPI wheel for every package, and the result is still held for a reviewer. The section opens with an "If your organization has Verified status" condition that the page never explains for others |
| "No `[build-system]`" | Also no `[tool]` tables, `dynamic`, URL or path dependencies, `# /// script`, `.python-version`, `.venv`, `requirements.txt`, `setup.py`, `Dockerfile` |
| No binaries except images/fonts; files under 256 KiB; at most 512 files | Right numbers, but these are "held for a reviewer", not blocked. Images must be complete PNG/JPEG/GIF/WebP |
| LICENSE and README of at least 40 words inside the bundle | Right. The README must be in the plugin folder (not the repository root); code-block words do not count; `license` in `plugin.json` can replace a LICENSE file |
| Name not reserved or taken | Right (Blocks); look-alikes and brand names are held, not blocked |
| Credentials through `userConfig` | Right (`sensitive: true`); not applicable here |
| Security scan on each version; a failed first scan is a rejection | Right |
| Undisclosed network destinations are a common rejection | Right ("Sends data to an undisclosed destination"); the README has to describe "everything the plugin runs, sends, or fetches", and a complete README "doesn't make a behavior allowed" |

## 2. Design chosen for the Claude Code launch

Two designs pass the written rules.

1. **Vendored source plus locked dependencies (chosen).** The plugin folder carries a generated copy of the core modules and a
   `uv.lock` of PyPI wheels; `.mcp.json` is the canonical `uv run --frozen ...`. It works today, before the package is on PyPI.
2. **Depend on `cassette-bio==0.1.0` from PyPI in the lock.** Smaller (no copy), but impossible before the package is uploaded, and
   the lock would hold the project's own wheel.

Trade-offs of design 1:

- The source is duplicated. `scripts/build_plugin_bundle.py` writes the copy, and `test_bundle_is_in_sync_with_source` fails when it is stale.
- scanpy is left out, so the plugin cannot read 10x `.h5`, loom or mtx files (it reads `.h5ad` and design files). With scanpy the lock was 420 KB,
  over the 256 KiB per-file limit. The error message says what to do.
- `uv.lock` is 15 KiB under the limit. A new dependency may push it over; a test fails at 252 KiB.
- The old `CASSETTE_SOURCE` override cannot exist in the Claude config: `${CLAUDE_PLUGIN_ROOT}` is the only variable allowed in the command.
  It still works for Codex, which keeps its `uvx --from` launch unchanged.
- The compliant launch is still held for a reviewer (above). The first install downloads about 125 MB of wheels (about 320 MB unpacked).

**Only after PyPI:** nothing blocks the submission on PyPI. After `cassette-bio` is published, the vendored copy can be dropped
(steps in `CONTRIBUTING.md`, "Releasing"). That would not remove the reviewer hold, and the directory page does not say whether it treats
a PyPI package differently from vendored source.

**One residual risk:** `.codex.mcp.json` sits in the same plugin folder and launches with `uvx`. The scanner is documented to read
`.mcp.json`; whether it reads `.codex.mcp.json` is not documented. If the portal's Validate flags it, submit from a branch or tag that
omits the Codex files (the Codex plugin is not part of this submission), or move that config out of `plugins/cassette/`.

## 3. Listing

**Name:** Cassette (`cassette`)

**Category:** Science / research (the marketplace entry uses `science`; pick the closest portal category)

**Short description (one line):** Curate perturbation-screen data (Perturb-seq / CRISPR screens): validate design files, compare screens before pooling, make leakage-safe splits and export with a provenance manifest.

**Long description:**

> Cassette helps Claude check and prepare Perturb-seq and CRISPR screen data. It validates screen design files line by line, explains
> what differs between screens (MOI, donor, cell line, protocol) before you pool them, makes train/validation/test splits that hold out
> whole perturbations, cell lines or donors, and exports a copy of a dataset with a provenance manifest: inputs, checksums, software
> versions, every transformation, and where each metadata value came from (read, inferred, curated, guessed or missing).
>
> It adds five commands, which run only when you call them (`/cassette:record`, `rewind`, `compare`, `splice`, `dub`), and three skills
> that Claude uses when they fit (`curate-screen`, `compare-screens`, `fair-benchmark`). All of them call one local MCP server with six
> tools. It runs on your computer, reads and writes the paths you or Claude name, and keeps no copy of your data.
>
> It checks metadata and makes splits. It does not analyse expression data, call hits, correct batch effects, or tell you whether a
> screen is good. It needs Claude Code (or Cowork on a computer) and [uv](https://docs.astral.sh/uv/). The first start downloads about
> 125 MB of Python packages from PyPI.

**Keywords:** perturb-seq, crispr, single-cell, anndata, curation, provenance

**Links:** homepage and repository `https://github.com/arunvenkatadri/cassette`; documentation `.../blob/main/plugins/cassette/README.md`;
support `.../issues`; privacy `.../blob/main/plugins/cassette/PRIVACY.md`. Licence Apache-2.0.

## 4. Answers to the form's questions

The portal asks the data-handling questions in its own words; these are the facts to answer from.

- **Does the plugin process personal data?** Only if the user's own files contain it (donor identifiers, for example). It reads those
  files on the user's machine, returns reports to Claude as part of the conversation, and does not store or transmit data itself.
- **Does it send data to other services?** No. Cassette's code makes no network calls. `uv` downloads the locked packages from PyPI
  (`pypi.org`, `files.pythonhosted.org`) on first start. Tool results are seen by Claude like any tool output.
- **Retention:** none by the plugin. Files it writes (splits, exports, manifests) stay where the user put them. A manifest records the
  input and output paths, checksums, the command line, software versions and the platform string.
- **Under 18:** not directed at children.
- **Credentials:** none; no `userConfig`.
- **Files and sandbox:** the tools read and write any local path named to them, with the user's permissions, with no sandbox. `export`
  and `upgrade_design` refuse to replace an existing output unless `overwrite` is true; the `dub` command asks before passing it.
- **Hooks, background processes, other MCP servers:** none. No hooks, no agents.
- **What it does not do:**
  - it does not analyse expression data, call hits, or correct batch effects;
  - "leakage-safe" means whole groups (perturbations, cell lines, donors) go to exactly one split; it does not know about shared
    batches, paralogs or genes in the same complex that fall on opposite sides of a split;
  - it does not read 10x `.h5`, loom or mtx files in this plugin;
  - it does not run on Claude chat or Cowork in the cloud (local servers are ignored there);
  - it does not include the experiment-proposer benchmarks. The project's own benchmarks
    ([findings](proposer-findings.md)) are retrospective, on one K562 essential-gene screen, with modest or negative results; no claim about
    proposing experiments, and none about improving model accuracy, is made for the plugin.

## 5. Steps for the owner in the portal

I did not log in or submit anything. These need the owner's account.

1. Merge the pull request that adds this bundle (the portal reads the tracked branch or tag, so it has to be on `main`, or tag a commit).
2. Confirm the plan and role: a paid claude.ai plan (Team or Enterprise), role Owner or one that can submit
   ([confirm you can submit](https://claude.com/docs/directory/publish.md#confirm-you-can-submit-to-the-directory)). Connect the GitHub account at claude.ai that can push to `arunvenkatadri/cassette`.
   The first organization to submit a repository folder holds the listing, so submit from the organization that should own it.
3. Open <https://claude.ai/directory/manage>, **Submit new**, **Plugin bundle**. Repository `arunvenkatadri/cassette`, plugin path
   `plugins/cassette`, tracked branch `main` (or a tag; a tag means each release changes the tag).
4. Select **Validate**. Read every finding. Expect: no **Blocks**; a **Policy hold** for the locked `uv run`; possibly a note on name
   availability ("Name is taken" blocks) and on `.codex.mcp.json` (see section 2). Fix and **Re-validate**.
5. Listing details: use section 3. The icon is taken from `plugin.json` only the first time you save or submit.
6. Data-handling and Compliance steps: use section 4; give a contact email for the compliance step (it is not in the repository).
7. Review and submit; choose how the directory finds new commits (GitHub push webhook or scheduled check) and whether to auto-publish.
8. Expect status Scanning, then In review (the reviewer hold). Status and appeals: `directory@anthropic.com` or Get help in the portal.
9. Optional: request Verified status (portal, Help and appeals, Request verified) if the portal says a plugin that runs PyPI packages needs it.
10. Optional: run `claude plugin eval` (the checklist recommends comparing output with and without the plugin).

## Sources

Read on 2026-12-27: [pre-submission checklist](https://claude.com/docs/plugins/pre-submission-checklist.md),
[submit](https://claude.com/docs/plugins/submit.md), [publish](https://claude.com/docs/directory/publish.md),
[submission status](https://claude.com/docs/directory/submission-status.md),
[platform support](https://claude.com/docs/plugins/platform-support.md), and the Claude Code docs for the
[plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference),
[CLI](https://code.claude.com/docs/en/plugins/cli-reference) and [marketplace](https://code.claude.com/docs/en/plugins/marketplace-reference).

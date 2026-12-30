# Claude plugin directory: submission material

Material for listing Cassette in the [Claude plugin directory](https://claude.com/docs/directory/publish.md). Nothing has been submitted.

## 1. What the portal said, and what we do about it

The owner ran **Validate** in the developer portal on `main` at b9a34b7 with plugin path `plugins/cassette` (the full plugin with a local MCP
server). The result was 3 blocking findings, 2 "will be refused" findings and 5 warnings. The decisive fact is that the owner's organisation
is **not Verified**, and the directory accepts local MCP servers, scripts and package files only from Verified organisations. The pre-submission
checklist only hinted at it (its pinning section opens with "If your organization has Verified status ...") and never said what happens
otherwise; the portal says it outright, and the portal wins where the two differ.

Decision:

- The directory submission is **`plugins/cassette-skills`**: Markdown skills, a manifest, an icon, a README, a privacy note and the licence.
  It has no server, no code and no package files, so it contains nothing a non-Verified organisation may not ship. It is submitted under the
  owner's personal organisation.
- The full plugin `plugins/cassette` (skills plus the local server) stays in the repository for people who install from it directly,
  which has no such restriction. It waits for Verified status before it can be listed.

### Portal findings against `plugins/cassette-skills`

`python scripts/check_directory_bundle.py plugins/cassette-skills` checks each clause below (labels B1 to B3 are the checker's) and the tests
run it; the same checker flags the full plugin on the clauses it breaks. A pass here is our reading of the portal's text, not the
portal's own check: the portal's Validate is the authority, and it has not been run on this folder.

**Blocking 1** ("MCP servers that run on the user's computer only from Verified organizations"): **pass.** The folder has no `.mcp.json`,
no `mcpServers` field and no server of any kind. `plugins/cassette` fails this clause by design.

**Blocking 2** ("scripts, programs, and other restricted files only from Verified organizations"), clause by clause:

| Clause (quoted from the finding) | Check | Result for `cassette-skills` |
| --- | --- | --- |
| Files that "isn't Markdown, text, JSON, YAML, or a PNG, JPEG, GIF, WebP, or ICO image" (whatever the name) | B2.1, by content | pass: 13 Markdown/text/JSON files and one PNG; no SVG |
| "each that starts with #!" | B2.2 | pass |
| "each that the plugin's text names in a command of a shell or an interpreter" | B2.3 | pass: no bundle file is named in a `bash`, `sh`, `python`, `node` ... command (and there is nothing runnable to name) |
| "or that has lines of code outside a fenced code block" | B2.4 | pass: every command is inside a fenced block; prose mentions subcommands and options only inside a sentence. The check flags lines that start like a command, indented lines and lines that are only inline code. README, LICENSE and NOTICE are exempt in the portal's text; the README is checked anyway |
| "each package manager's configuration file or list of packages" | B2.5 | pass: no `package.json`, `requirements.txt`, `pyproject.toml`, `uv.lock` or the like |
| "each .txt file in a requirements folder"; "each build file" | B2.6 | pass |
| "each file that an install leaves out or replaces, such as .claude-directory-proof.json"; "each CLAUDE.md, CLAUDE.local.md, and AGENTS.md in upper or lower case" | B2.7 | pass (the repository's `AGENTS.md` is at the repository root, outside the plugin folder) |
| JSON files: not "in a .claude folder", not "named like one of Claude Code's own", no "hooks, env, permissions, or a server's command", not over 1 MiB | B2.8 | pass: the only JSON is `.claude-plugin/plugin.json` |
| "each hooks.json, .lsp.json, and monitors.json", "each such .mcp.json", files in `output-styles/` | B2.10 | pass: none |
| Markdown "in another commands or agents folder that has hooks, mcpServers, a tool grant, or a ! shell line" | B2.11 | pass: no `commands/` or `agents/` folder; no skill has `allowed-tools`, hooks or a leading `!` line |
| "each node_modules, .claude/skills ... folder, each .claude-plugin folder but the plugin's own, each JSON or YAML file in egress/, and each file in .claude-plugin that isn't plugin.json, an image, or a marketplace.json" | B2.12 | pass: `.claude-plugin/` holds `plugin.json` and `icon.png` only |
| "each file whose path holds a character or a name that not every computer keeps" | B2.13 | pass: lowercase names, no colons, no Windows device names |
| "export again without metadata or remove each image that looks like it holds a zip archive" | B2.14 | pass: the PNG has no text or EXIF chunks and no archive signature |
| "put a backtick before each such @" | B2.17 | pass: there is no `@` anywhere in the folder (the install line uses `--marketplace`, which the validator itself recommends) |
| "save each text file as UTF-8 with no NUL bytes" | B2.1 | pass |
| "keep files other than images to 500 KiB together" | B2.15 | pass: 45,513 bytes (44 KiB) |
| "no line that a warning says a community plugin must take out" (lines that change where packages come from) | B2.16 | pass: no index, registry or proxy settings anywhere; the checker also rejects any install command or package launcher in any text |
| "In documentation, link to the package manager's own instructions instead" | n/a | done: each skill links to the PyPI project page, `https://pypi.org/project/cassette-bio/`, and contains no install command. See "Install wording" below |
| "To ship a skill or instructions for Claude, put them in skills/" | n/a | done: eight skills under `skills/` |
| "put the plugin in a subfolder and submit that folder" | n/a | done: submit `plugins/cassette-skills` |

**Blocking 3** ("fields outside the allowed lists only from Verified organizations"): **pass.** `plugin.json` has `name`, `displayName`,
`version`, `description`, `author`, `license`, `homepage`, `repository`, `keywords` (all read by Claude Code) and the listing fields `icon`,
`documentationUrl`, `supportUrl` and `privacyPolicyUrl` (the finding's own example of a field only the directory reads). It has no `network`
field (the earlier manifest had one; the skills plugin makes no network requests, so there is nothing to declare), no
`mcpServers`, `hooks`, `commands` or `agents`, no repeated field, and no text field over 1,000 bytes. There is no `package.json`.

**Will be refused** ("Only Verified organizations can run commands from hooks, local MCP servers, a headersHelper, monitors, settings,
or inline shell"): **pass.** None of those exist in the folder. The skills tell Claude to run `cassette` commands in the user's terminal;
that is an instruction to Claude, not a command the plugin runs, and Claude Code asks the user before it runs it. (Whether the portal's scan
treats fenced shell blocks in a skill as "inline shell" is not stated; the portal's `!` shell-line syntax is not used.)

**Warnings:**

| Warning | Result |
| --- | --- |
| An unknown field ("remove it, unless it's a listing field that only the directory reads") | pass: `network` is gone; the remaining non-Claude fields are the directory's listing fields |
| `icon` "is read only by the directory" | expected and accepted: it is a listing field |
| The `cassette` server "is a local stdio server that runs in Claude Code and Cowork, not on claude.ai" | gone: no server |
| "Move the icon to .claude-plugin/icon.png ... If icon names the old path, change it" | done: `icon` is `./.claude-plugin/icon.png` |
| "one image was let through" | the one image is the icon (a placeholder, see below) |

Also checked locally: `claude plugin validate ./plugins/cassette-skills --profile directory --strict` and `claude plugin validate .` pass
(Claude Code 2.1.346), and the plugin installs from this repository's marketplace into a throwaway config directory.

### Install wording

The finding says to "link to the package manager's own instructions" in documentation. The skills therefore say only: if the shell
reports `cassette` is not found, stop, say the Cassette command-line tool is installed separately, and give the PyPI project page
(`https://pypi.org/project/cassette-bio/`, "the package is named cassette-bio; it provides the command and needs Python 3.11 or newer"). They never write `pip install ...` or any launcher, and they tell Claude not to install it itself. The PyPI page of release 0.1.0
still shows the old README (it says the package is not on PyPI yet); release 0.1.1 replaces it, so the page is only helpful once 0.1.1 is published.

### What the skills-only edition can and cannot do, compared with the full plugin

| | `cassette-skills` | `cassette` (full) |
| --- | --- | --- |
| Commands and skills | the same five commands and three skills, rewritten for the command line | same |
| How Claude reaches Cassette | runs `cassette ...` in your terminal (you approve each call, or allow the pattern) | calls six MCP tools |
| Install | needs the `cassette` command installed separately; without it each skill stops and says so | needs only `uv`; fetches the package from PyPI on first start |
| Inputs | everything the command line reads, including 10x `.h5`, loom and mtx (it uses the full package) | the same (the full plugin uses the full package since this change) |
| Output files | reads the written split and manifest files | gets the same data from tool results |
| Network | none by the plugin; installing the command is the user's step | uv downloads packages on first start |
| Directory | listable by a non-Verified organisation | needs Verified status |
| Trade-offs | no structured tool calls, so more shell approvals; behaviour depends on Claude following the Markdown steps (the tests check the commands and JSON keys the skills name against the real CLI, not Claude's behaviour) | structured results, but cannot be listed yet |

## 2. Listing for `cassette-skills`

**Name:** Cassette skills (`cassette-skills`). The `name` rule is lowercase letters, digits and hyphens, built around the product name, not a
reserved word; whether another organisation already uses it can only be checked in the portal (a clash blocks; rename in the manifest,
the marketplace entry and the test constants if so). The portal did not flag the name `cassette` for the full plugin, which suggests
that name is free too, but nothing says it is reserved for this organisation.

**Category:** Science / research (the marketplace entry uses `science`; pick the closest portal category).

**Short description:** Skills for curating perturbation-screen data (Perturb-seq / CRISPR screens) with the Cassette command-line tool: validate design files, compare screens before pooling, make leakage-safe splits, export with a provenance manifest.

**Long description:**

> Cassette skills teach Claude to check and prepare Perturb-seq and CRISPR screen data with the Cassette command-line tool. They
> validate screen design files line by line, explain what differs between screens (MOI, donor, cell line, protocol) before you pool them,
> make train/validation/test splits that hold out whole perturbations, cell lines or donors, and export a copy of a dataset with a
> provenance manifest: inputs, checksums, software versions, every transformation, and where each metadata value came from (read,
> inferred, curated, guessed or missing).
>
> It adds five commands that run only when you call them (`/cassette-skills:record`, `rewind`, `compare`, `splice`, `dub`) and three skills
> that Claude uses when they fit (`curate-screen`, `compare-screens`, `fair-benchmark`). The plugin is only instructions: it has no server, no code
> and no hooks. Claude follows them by running the `cassette` command in your terminal, so the command-line tool must be installed
> separately (the plugin links to its PyPI page and does nothing else if it is missing).
>
> It checks metadata and makes splits. It does not analyse expression data, call hits, correct batch effects, or tell you whether a screen is good.

**Keywords:** perturb-seq, crispr, single-cell, anndata, curation, provenance

**Links:** homepage and repository `https://github.com/arunvenkatadri/cassette`; documentation `.../blob/main/plugins/cassette-skills/README.md`;
support `.../issues`; privacy `.../blob/main/plugins/cassette-skills/PRIVACY.md`. Licence Apache-2.0.

**Icon:** `plugins/cassette-skills/.claude-plugin/icon.png` is the owner's design (a cream cassette on dark navy, two orange reels joined by a
teal double helix), resized to a 1024 x 1024 PNG with no metadata chunks and no archive signature (the directory takes a square PNG or JPEG
of 512 to 2048 px under 2 MB, not SVG). Other sizes and the original 1254 px file are in `design/icons/owner/`, outside the bundle. At 48 px
the helix rungs and the two small dots are marginal; `design/icons/owner/small-size-variant.svg` is a simplified option, not applied.
**The portal may take the icon only the first time the plugin is saved or submitted**, so settle the design before the first submission.

## 3. Answers to the form's questions

- **Does the plugin process personal data?** Only if the user's own files contain it (donor identifiers, for example). The plugin is
  instructions; the Cassette command-line tool reads those files on the user's machine, and what it prints is read by Claude as part of the
  conversation. The plugin stores and transmits nothing itself.
- **Does it send data to other services?** No. The plugin makes no network requests, and Cassette makes none when it runs these
  subcommands. The user installs the command separately from PyPI.
- **Retention:** none by the plugin. Files the commands write (splits, exports, manifests, curated designs and their sidecars) stay where the user put them.
- **Under 18:** not directed at children.
- **Credentials:** none; no `userConfig`.
- **Files and sandbox:** the commands read and write any local path they are given, with the user's permissions and no sandbox. `export` and
  `upgrade` refuse to replace an existing output unless `--force` is given, and the skills ask first.
- **Hooks, background processes, MCP servers, scripts:** none.
- **What it does not do:**
  - it does not install the command-line tool, and without it each skill only explains how to get it;
  - it does not analyse expression data, call hits, or correct batch effects;
  - "leakage-safe" means whole groups (perturbations, cell lines, donors) go to exactly one split; it does not know about shared batches,
    paralogs or genes in the same complex that fall on opposite sides of a split;
  - it does not include the experiment-proposer benchmarks. The project's own benchmarks ([findings](proposer-findings.md)) are
    retrospective, on one K562 essential-gene screen, with modest or negative results. No claim about proposing experiments, and none about
    improving model accuracy, is made for the plugin.
  - it does not claim to replace the MCP server: the tools `validate_design`, `compare_screens`, `make_splits`, `export`, `trace_provenance` and
    `upgrade_design` belong to the full plugin and are not part of this listing.

## 4. Verified status

What it would unlock, per the portal's findings: local MCP servers, scripts and other restricted files, and fields outside the allowed
lists, so the full `cassette` plugin could be listed. It also decides whether a plugin may run packages from npm or PyPI (the
pre-submission checklist's pinning section opens with "If your organization has Verified status, a plugin can run packages from npm or
PyPI").

**Open question:** even for a Verified organisation, the "will be refused" finding says a command may point at "a plain shell script ...
no package launcher such as npx, uvx, pipx, or bun (naming one counts too), and no command that can install or change packages, such as npm
ci, npm prune, or uv run". The checklist's Python recipe, by contrast, is a `uv run --frozen ...` entry in `.mcp.json`. The two statements
disagree on whether a Verified organisation may run `uv run` at all. The earlier locked launch (vendored code, committed `uv.lock`, `uv run
--frozen`; commit b9a34b7) may therefore still be refused after the organisation is Verified. Ask `directory@anthropic.com` or use Help and
appeals in the portal before putting more work into it. The checklist also says that even a compliant `uv run` is held for a human review.

**How to request it:** in the developer portal, Help and appeals, Request verified. Per the docs read for this work, it needs a paid plan and a
proven domain, and Anthropic decides. Requesting it is the owner's step; nothing here does it.

## 5. Codex

Codex has its own plugin directory with its own rules, which were not checked here beyond OpenAI's build page. What was tested: the same
folder installs in Codex unchanged. `codex plugin marketplace add <repo>` followed by `codex plugin add cassette-skills@cassette` in a
throwaway `CODEX_HOME` installs and enables it, and the cached copy holds all eight skills (Codex reads the Claude-compatible manifest and
marketplace; `tests/test_plugin.py` does this). Not tested: that Codex then offers the skills to a model, which needs a logged-in Codex session.

A Codex-first variant would add OpenAI's portable manifest, a root `plugin.json` with
`"$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"`, plus `name`, `version` and `description` (its docs say portable
packages find skills in the root `skills/` folder, so no `skills` field), and for the five commands an `agents/openai.yaml` in each skill
folder with `policy.allow_implicit_invocation: false`, so Codex does not start them on its own. Those files were deliberately **not**
added: the Claude finding restricts JSON files, fields and `agents` folders, and a root `plugin.json` named like Claude Code's own manifest, with a
`$schema` field, could be read as a violation. The Claude folder stays clean; build a Codex variant from it when a Codex submission is wanted.

## 6. Steps for the owner in the portal

1. Merge the pull request that adds `plugins/cassette-skills`, so `main` carries it (the portal reads the tracked branch or tag).
2. Decide whether to keep the icon as it is or use the simplified small-size variant (`design/icons/README.md`). The icon may only be taken the first time.
3. Make sure the personal organisation's plan and role can submit
   ([confirm you can submit](https://claude.com/docs/directory/publish.md#confirm-you-can-submit-to-the-directory)) and that its claude.ai
   account has your GitHub account connected. The first organisation to submit a repository folder holds the listing.
4. Open <https://claude.ai/directory/manage>, choose **Submit new**, then **Plugin bundle**. Repository `arunvenkatadri/cassette`, plugin
   path `plugins/cassette-skills`, tracked branch `main` (or a tag; then each release changes the tag).
5. Select **Validate**. Expect no blocking findings. If **Name is taken** appears, rename in `plugin.json`, the marketplace entry and the
   test constants and validate again. Anything else, send me the report.
6. Listing details from section 2; data-handling and compliance answers from section 3. The compliance step needs a contact email (not in the repository).
7. Review and submit. Choose how the directory finds new commits (GitHub push webhook or scheduled check) and whether to auto-publish.
8. Expect Scanning, then In review. A plugin with no scripts or launchers should not be held for the pinned-package reason that the full
   plugin would be, but a reviewer still reads the first version. Contact: `directory@anthropic.com`, or Get help in the portal.
9. Publish 0.1.1 to PyPI before submitting, if possible: the skills link to the project's PyPI page, and the page for 0.1.0 still says
   "not on PyPI yet".
10. Optional: request Verified status (section 4); run `claude plugin eval` to compare output with and without the plugin.

## Sources

The portal's findings as pasted by the owner on 2026-12-30, and, read on 2026-12-27:
[pre-submission checklist](https://claude.com/docs/plugins/pre-submission-checklist.md),
[submit](https://claude.com/docs/plugins/submit.md), [publish](https://claude.com/docs/directory/publish.md),
[submission status](https://claude.com/docs/directory/submission-status.md),
[platform support](https://claude.com/docs/plugins/platform-support.md), the Claude Code
[plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference) and
[marketplace](https://code.claude.com/docs/en/plugins/marketplace-reference) references, and OpenAI's
[Codex plugin build page](https://developers.openai.com/codex/plugins/build).

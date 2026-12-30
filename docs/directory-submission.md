# Plugin directory submission material

Material for listing Cassette in two plugin directories. Part 2's Codex edition has been published (see the status note at the start of Part 2); Part 1 is unchanged by that.

- Part 1, below: the [Claude plugin directory](https://claude.com/docs/directory/publish.md), for `plugins/cassette-skills`.
- Part 2, [Codex plugin directory](#part-2-codex-plugin-directory): OpenAI's directory shared by ChatGPT and Codex, for `plugins/cassette-skills-codex`.

# Part 1: Claude plugin directory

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

The Claude folder also installs in Codex unchanged (`codex plugin marketplace add <repo>`, then `codex plugin add cassette-skills@cassette`;
`tests/test_plugin.py` does this). That is not a Codex listing. The Codex directory has its own rules, a different manifest and a ZIP upload,
and the Claude folder is deliberately left as the portal accepted it (no `plugin.json` at its root, no `agents/` folders, no `$schema`). The
Codex edition is a separate folder, `plugins/cassette-skills-codex`; see [Part 2](#part-2-codex-plugin-directory).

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

## 7. The directory review "Needs you": what was found, what changed, and the appeal

The review of `plugins/cassette-skills` came back "Needs you" with this message: "This plugin does something that needs a person's
approval. For example, it might send data elsewhere, send the user's key to a second domain, or fetch its instructions from a server. Or it
might run a little-known package, have Claude or the user install another plugin, or make a lasting change to the user's machine. Remove
that behavior and push the change. If the plugin needs it, appeal and say why." It does not say which behaviour. This section is the audit
of every file in the folder against each trigger (read from `main` at 0.1.1, then re-read after the fix), the change made, and the appeal
for the one trigger that cannot be removed.

### Audit

| Trigger | Matched? | Evidence (file, what it says) |
| --- | --- | --- |
| Sends data elsewhere | No | No file contains a command that sends anything: every fenced command in the eight `SKILL.md` files starts with `cassette` and is `--version`, `validate`, `compare`, `split`, `export`, `trace`, `schema` or `upgrade`. There is no `curl`, `wget`, `git`, MCP server, hook or script in the folder (`.claude-plugin/plugin.json` holds only descriptive fields, the icon path and URLs to the repository, documentation, support page and privacy page; no hooks, MCP servers or commands). The `cassette` package code those subcommands run has no network code (no `urllib`, `requests`, `httpx`, `socket`, `subprocess` or similar under `src/cassette`). `README.md` ("Fetches. Nothing.") and `PRIVACY.md` say so. Claude reads the commands' output, which is the user's own data, inside the conversation; nothing in the bundle sends it anywhere else. |
| Sends the user's key to a second domain | No | The folder contains no key, token, secret or environment-variable use, and no domain that receives anything. The only URLs are `github.com/arunvenkatadri/cassette` pages, `pypi.org/project/cassette-bio/` and apache.org licence links, all inert text (see the next row). |
| Fetches instructions from a server | No, with one tightening | The skills contain no fetch. Before the fix they told Claude to "point them to the installation instructions at" the PyPI page and did not say that Claude should not open it itself; now each skill says "Only give them the link… do not open or fetch the link yourself". The skills also never tell Claude to read a URL for further instructions. |
| Runs a little-known package | **Yes, unavoidable** | The skills exist to drive the `cassette` command, which comes from the PyPI package `cassette-bio` (new, small, one maintainer, Apache-2.0). The user installs it themselves; the plugin does not. This is the one remaining trigger and the subject of the appeal below. Before the fix the skills did not check that `cassette` on the PATH was the right program; now each requires `cassette --version` to print a line starting with "cassette" and a version, and otherwise stops. |
| Has Claude or the user install another plugin | Matched before the fix, now removed | `plugins/cassette-skills/README.md` (0.1.1) had a line `/plugin install cassette-skills --marketplace arunvenkatadri/cassette` and a paragraph pointing to the full plugin `cassette`, which starts a local MCP server. Both are gone; the README now says only "Install Cassette skills from the Claude plugin directory." No file in the bundle mentions a marketplace or the full plugin, and the bundle checker and `test_skills_never_install_fetch_or_suggest_other_plugins` fail if one does. |
| Makes a lasting change to the user's machine | Matched in part before the fix, now narrowed | The skills install nothing, write no settings and change no permissions. The commands do write files: `export` (data plus a manifest), `upgrade` (a v2 copy), `split -o` (a split file) and, in `curate-screen`, the curated design and its sidecar. `export` and `upgrade` refuse to replace an existing file unless `--force` is given (never passed by a skill). `split -o` does **not** refuse: `SplitResult.write` in `src/cassette/splits.py` replaces an existing file. Before the fix `splice`, `fair-benchmark` and `curate-screen` chose output paths themselves. Now they use a path the user named, or propose one and get agreement first, check that nothing exists there and ask before replacing it. |

Two things the audit did **not** find, so nothing was changed for them: no skill uses `allowed-tools` or inline shell (`!`) injection, so
there is nothing that runs without the normal permission prompt; and no skill reads or writes outside the paths the user names.

### What changed in the pull request

- All eight skills: the "Before you start" step now (1) requires `cassette --version` to print a line that starts with "cassette"; (2) if
  not, stops and gives the user only the link to the PyPI project page; (3) forbids Claude from installing, opening or fetching it, or
  looking for another copy; and (4) forbids a hand-made substitute for the tool.
- `splice`, `fair-benchmark`, `curate-screen`: user-agreed output paths and an existence check before any write (see above).
- Bundle `README.md`: removed the plugin-install line and the pointer to the other plugin; described the file writes accurately.
  `claude plugin validate --profile directory --strict` still passes but now gives one piece of advice (not a finding): the README has no
  `/plugin install cassette-skills --marketplace <owner>/<repo>` line. That line installs this plugin itself, not another one, but it is
  exactly the kind of text a reviewer could read as "have the user install a plugin", so it was left out. It can be put back if the
  appeal is refused for another reason.
- `scripts/check_directory_bundle.py` and `tests/test_plugin.py`: the checker now reports any plugin or marketplace install wording and any
  URL outside the repository, the PyPI project page and the Apache licence; tests check every fenced command, the install guard and the
  write guard.
- Not changed: the version (still 0.1.1), the manifest, the full plugin in `plugins/cassette`, and the CLI itself. A later CLI release could
  make `split -o` refuse to overwrite without `--force`, as `export` and `upgrade` already do; the skills' check would then be a second
  layer rather than the only one.

### Appeal text (paste into the review's appeal box)

> **What the plugin needs.** Cassette skills are eight Markdown skills and no code: no hooks, MCP server, scripts, launchers or network
> calls. Each skill tells Claude to run the user's own, already installed `cassette` command-line tool (`validate`, `compare`, `split`,
> `export`, `trace`, `schema`, `upgrade`) on files the user names, and to report the output.
>
> **Why.** The skills are a front end for that tool. Checking perturbation-screen design files, comparing screens and making
> leakage-safe splits are done by the tool's code; a skill that did them by hand would give users unreliable answers. The tool is a small,
> new PyPI package (`cassette-bio`), which is the only "little-known package" involved.
>
> **What it does not do.** The plugin makes no network requests and downloads nothing. Claude is told never to install the tool, never to
> use `pip`, `uvx`, `curl` or any fetch-and-run, never to open or fetch the link it gives the user, and to stop if `cassette --version`
> does not print a line starting with "cassette" and a version. The plugin does not install or mention any other plugin, handles no keys or
> tokens, and changes no settings or permissions. The commands write only to paths the user has agreed to, and `export` and `upgrade`
> refuse to overwrite an existing file without `--force`, which the skills never pass; for `split`, the skills check that the output file
> does not exist and ask before replacing one. The `cassette` package has no code that makes network requests or starts other programs.
>
> **Where to check each claim.**
> - Source: <https://github.com/arunvenkatadri/cassette>, plugin folder `plugins/cassette-skills` (14 files: eight `skills/*/SKILL.md`,
>   `README.md`, `PRIVACY.md`, `LICENSE`, `NOTICE`, `.claude-plugin/plugin.json` and `.claude-plugin/icon.png`).
> - Package: <https://pypi.org/project/cassette-bio/>, versions 0.1.0 and 0.1.1 (wheel and sdist), licence Apache-2.0, the same code
>   as the repository tags `v0.1.0` and `v0.1.1`. The skills use only options present since 0.1.0.
> - Licence: Apache-2.0, `LICENSE` in the plugin folder and in the repository root.
> - No network or process code: search `src/cassette` for `urllib`, `requests`, `httpx`, `socket`, `subprocess`, `os.system` (no hits);
>   the bundle's `README.md` ("Fetches. Nothing.") and `PRIVACY.md` state it.
> - Behaviour of the skills: `scripts/check_directory_bundle.py plugins/cassette-skills` and `tests/test_plugin.py`
>   (`test_skills_never_install_fetch_or_suggest_other_plugins`, `test_skills_agree_writes_with_the_user_before_creating_files`) check the
>   rules above on every change.

The fix only takes effect for the reviewer once the pull request is merged to `main`, because the directory reads `plugins/cassette-skills`
from the tracked branch. Merge first, then resubmit or appeal, so that the text above matches what the reviewer sees. No new version is needed for these changes.

## Sources for part 1

The portal's findings as pasted by the owner on 2026-12-30, and, read on 2026-12-27:
[pre-submission checklist](https://claude.com/docs/plugins/pre-submission-checklist.md),
[submit](https://claude.com/docs/plugins/submit.md), [publish](https://claude.com/docs/directory/publish.md),
[submission status](https://claude.com/docs/directory/submission-status.md),
[platform support](https://claude.com/docs/plugins/platform-support.md), the Claude Code
[plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference) and
[marketplace](https://code.claude.com/docs/en/plugins/marketplace-reference) references.

# Part 2: Codex plugin directory

Material for listing Cassette in OpenAI's plugin directory, the one ChatGPT and Codex share. The submission is
**`plugins/cassette-skills-codex`**: Markdown skills, a manifest, an icon, a README, a privacy note and the licence, with no local server, no
scripts and no package files.

**Status: published (2026-12-30).** The Codex edition is listed in OpenAI's plugin directory:
<https://chatgpt.com/plugins/plugins_6b355f5d23948191bdb1fb42bd52c5a6>. What the portal did, as reported by the owner who uploaded it:

- It **required a terms of service URL** (`interface.termsOfServiceURL`), as recorded under C5, although the documentation calls the field optional
  for a skills-only plugin.
- It **accepted `requires_local_executor`** from this publisher, so the open question in C1 (whether a publisher that is not an approved partner may
  declare it) is settled for this publisher: the field was not refused and was not removed.

The README now gives this listing as the first, recommended way to get the skills in Codex, and says it is the skills-only edition and that the
`cassette` command-line tool is installed separately from PyPI (`cassette-bio`); the install from GitHub of the full plugin is the alternative. The
text below was written before the upload and is kept as it was, except where it says otherwise; a change to the published edition needs a new ZIP.

## C1. What OpenAI's documentation says

Every statement below is from OpenAI's published pages, read on **2026-12-30** (list in [C9](#c9-sources)). Where the pages are silent
that is said. The pages describe a portal at <https://platform.openai.com/plugins>; the portal itself was not opened.

**Can a publisher who is not an approved partner list a skills-only plugin? Yes, by the documentation, with one thing that is not settled for us.**

| Question | What the pages say |
| --- | --- |
| Is a skills-only plugin a supported submission? | Yes. "Your plugin can include MCP connections, skills, or both." The portal has a **Skills only** path for "skill ZIP packages"; the guide for people with a Claude plugin lists "Skills and no MCP server" as "Upload a skills-only plugin". The guidelines cover "MCP and skills-only plugins". |
| Who may publish? | "All plugin submissions must come from verified individuals or organizations" (guideline 2.1): individual or business verification in the Platform organisation settings. An organisation owner can submit; other members need **Apps Management Write**. The directory shows the name of the verified developer identity, whatever the manifest says (`developer_name_defaulted`). No page requires a partner agreement or an allowlist for a skills-only plugin. |
| What is limited to approved partners? | Local MCP servers: "Local MCP submissions are limited to approved partners ... have your submitting organization allowlisted"; the **Skills only** upload "skips MCP settings unless your organization has approval for local MCP submissions" (`mcp_configuration_excluded`). Plugin templates are for "trusted developers". This edition has no MCP server, so none of it applies. |
| Is there a Verified-only list of allowed files and fields like the Claude directory's? | No such list is published. Skill folders may hold "scripts, references, and assets". The errors reference lists structural and size limits only (below). The "no scripts, no package files, no server" rules in this edition are the project's own (labelled `house` in the checker), made so the folder could never trip a stricter reading. |
| Do skills get scanned? | Yes. "Passing safety and security scans for every bundled skill. Scans can take up to 2 hours", and "required skill scans must finish successfully before you can submit". What the scan looks for is not published, so a pass cannot be predicted. |
| Review | "Every plugin must complete OpenAI review"; feedback arrives by email; an appeal is a reply to the rejection email. Skills-only plugins need no MCP test cases, demo recording or reviewer credentials ("Skills-only plugins don't need MCP app review cases or a demo recording"). |

**The one open question (settled on 2026-12-30: the portal accepted `requires_local_executor` from this publisher): our skills run a program on the user's computer.** Two pages bear on it, and neither says whether a publisher who is
not a partner may list such a plugin:

- *Submit desktop-only plugins*: "Desktop-only plugins require local execution on the user's computer. This includes most plugins with a local
  (stdio) MCP server and plugins that call local programs." They get a **Desktop only** badge and install only from the ChatGPT desktop app.
  For a skills-only plugin that needs this, set `requires_local_executor` to `true` in `extensions.com.openai` of the root `plugin.json`, "Follow the
  standard submission flow. If the portal reports that the field isn't allowed, send your submitting organization's ID to your OpenAI
  representative to confirm submission access." So the field may be refused for an organisation that has not been confirmed, and the pages do
  not say which organisations are confirmed.
- *Submit your Claude Code plugin to OpenAI*: "Contact your OpenAI partner before submitting if the plugin's core value requires local execution,
  arbitrary access to files on the user's computer, hardware or application access, offline operation, or inbound channel messages. These
  cases may need product-specific review."

Cassette's skills do exactly that (they run `cassette` and read and write the user's files), so the listing may be sent to product-specific
review or may need the organisation to be confirmed. The pages do not say it cannot be listed, so it was built; whether the portal accepts it
is known only by uploading it. The edition declares `requires_local_executor: true` because it is true. **What to do if the portal says the field
is not allowed:** do not remove the field to get past it (the listing would then say nothing about needing a local program, and in a chat
without a shell every skill would stop at its version check). Ask OpenAI support, or an OpenAI contact if the owner has one, to confirm
submission access for the organisation, quoting the desktop-only page. There is no public support address in the pages read; use the help
link in the portal. A reasonable fallback if OpenAI declines: keep distributing the edition from this repository (below), which has no such rule.

Other facts that shape the work:

- "Adding an MCP server to an existing skills-only plugin is not currently supported." If the full plugin (with its server) is ever listed, it needs
  a separate listing. That is why this edition is named `cassette-skills-codex` and leaves the name `cassette` free.
- A repository-level `.agents/plugins/marketplace.json` takes precedence over `.claude-plugin/marketplace.json` in Codex (tested with Codex CLI
  0.177.4: with both present, only the `.agents` one was listed). Adding one would hide `cassette` and `cassette-skills` from Codex users, so the
  edition has **no entry in a repository marketplace**. The portal takes a ZIP; to try the edition locally, see C5.
- The guidelines the listing text answers to: names must not be "overly generic ... single-word dictionary terms that aren't explicitly tied to
  your brand" and must not end in "Plugin" (1.3), so the display name is **Cassette Screen Curation**; the plugin must not imply OpenAI made or
  endorses it (1.1c); a support contact (2.2) and a privacy policy with data categories, purposes, recipients, retention and controls (4.1) are required;
  no pricing or promotion in the text (1.3).
- "Public URLs must be accessible and identify the same publisher as the submission." The URLs are the project's public GitHub repository, so the
  verified developer identity should be the one that owns `github.com/arunvenkatadri`; the pages do not say how the match is judged.
- The skills' own wording was checked against OpenAI's guide for converting Claude plugins: no skill names Claude, and none uses `$ARGUMENTS`, `!` lines
  or artifacts. OpenAI's skills page asks that instructions make "the priority of explicit user instructions over skill guidelines clear" when written
  for its newest models. The skills here are the Claude edition's text and were not reworded for that; see C6.
- **After the Claude directory review (section 7): what the removed install line would have satisfied.** Pull request 3 took the install command
  and the pointer to the full plugin out of the Claude bundle's README, and made the skills stop with only the PyPI link. The same fixes are in the
  Codex edition (the skills are the updated text; its README never told the agent to install anything and now has no pointer to another plugin).
  Checked against the OpenAI pages recorded above: nothing in them requires an install instruction or a link to another plugin. The nearest
  requirements are the ones the listing already meets: skills that depend on a local program must not hide it (the conversion guide: confirm each skill
  "doesn't depend on undeclared local packages, files, or credentials"), which is met by `requires_local_executor`, the long description, the README and the
  skills' own version check, none of which installs anything; and a skills-only plugin must not need "a credential or a setting that must persist"
  (it needs neither). Nothing is missing because of the removal. What OpenAI's scan will make of a skill that runs shell commands is unknown (C1).

## C2. What was built

`plugins/cassette-skills-codex/` (the checker's `--zip` option writes the folder as the ZIP the portal takes, plugin files at the archive root):

| File | Purpose |
| --- | --- |
| `plugin.json` | OpenAI's portable (Agent Plugins) manifest: `$schema`, `name`, `version`, `description`, `author`, `homepage`, `repository`, `license`, `keywords`, and under `extensions.com.openai` the listing `interface`, `publication.release_notes` and `requires_local_executor`. Chosen over `.codex-plugin/plugin.json` because the build page says "new packages should use this format" and the older file "remain[s] supported as a compatibility fallback" |
| `skills/<name>/SKILL.md` (8) | The skills of `plugins/cassette-skills`, same text; only the front matter differs: `name` and `description` only (`argument-hint` and `disable-model-invocation` are read by Claude Code only). A test keeps the bodies identical |
| `skills/<name>/agents/openai.yaml` (8) | `interface.display_name` and `short_description` (required when the file exists); the five commands add `policy.allow_implicit_invocation: false` so Codex runs them only when called |
| `assets/icon.png` | The owner's icon (1024 x 1024 PNG, byte-identical to the one in both Claude plugins and to `design/icons/owner/cassette-icon-1024.png`), used for both `composerIcon` and `logo`. The simplified small-size variant and the candidates are not used |
| `README.md`, `PRIVACY.md`, `TERMS.md`, `LICENSE`, `NOTICE` | Documentation, the privacy policy and the terms of use the listing links to, Apache-2.0 |

Not in it, on purpose: any MCP file, `.app.json`, hooks, `apps`, a `review` block (MCP only), `author.email` (no email address is published in the
bundle), scripts, package or lock files, a dark icon, a brand colour (the owner has not chosen one), and translations.

Names: package `cassette-skills-codex`; skills appear as `cassette-skills-codex:record` and so on (the combined name must stay within 64
characters); users call the commands as `$cassette-skills-codex:record`.

## C3. How the folder is checked

`python scripts/check_codex_bundle.py plugins/cassette-skills-codex` (CI runs it in the `bundles` job; the tests run it too). Findings are labelled
with OpenAI's own error code where the errors reference has one, `house` for the project's added rules, and `layout` otherwise. It checks:

| Area | Rules, from the errors reference |
| --- | --- |
| Archive (also run on the built ZIP) | non-empty; at most 5,000 entries, 512 MiB unpacked, 100 MiB per entry, 100 MB compressed; paths relative, with `/`, no `..`, no empty segment, no outer whitespace, at most 20 segments, unique after case and Unicode normalisation, no file that is also a folder; regular files only (no symlinks) |
| Manifest | root `plugin.json` with the `$schema`; `name` at most 64 characters, lowercase letters, digits and single hyphens; semantic `version`; `description` non-empty and at most 1,024; `author.name` at most 120; HTTPS URLs; at most 25 keywords |
| Listing | `displayName` and `shortDescription` one line, at most 30; `longDescription` at most 4,000; `developerName` at most 80; `category` one of the thirteen listed; `capabilities` at most 20 of at most 120; URLs HTTPS, no credentials, at most 1,024; at most 3 starter prompts of at most 128, unique, no `@`; `composerIcon` and `logo` required, `./`-prefixed, inside the plugin |
| Images | PNG, JPEG, WebP or SVG by content and extension; square; at least 48 px; raster at most 4096 px; at most 5 MiB |
| Skills | `skills/<name>/SKILL.md` as an immediate child; no hidden folder; UTF-8; YAML front matter that is closed; `name` and `description` (at most 1,024) non-empty; body non-empty; `plugin:skill` at most 64 characters; names unique; `agents/openai.yaml` has `interface.display_name` and `short_description`, and `policy` only `products` and `allow_implicit_invocation` |
| House rules | no MCP, app, hook or agent-instruction file or folder; no script, build or package file; only Markdown, JSON, YAML and images; no `#!`; no install command, package launcher or package source in any text; no email address; no instruction to install anything, no mention of a plugin install or a marketplace, no pointer to another plugin or folder, and links only to the project's own pages (the Claude review's trigger list); every code block in a skill is a `cassette` command, the first is `cassette --version`, and the text stops on anything but a version line and only gives the PyPI link; `splice`, `fair-benchmark`, `curate-screen` and `dub` agree writes with the user first (`split -o` overwrites silently); no Claude-only front matter; `requires_local_executor` is `true`; no `review` block; README, privacy note, terms page and licence present (each page at least 40 words); `privacyPolicyURL` and `termsOfServiceURL` required and pointing at `PRIVACY.md` and `TERMS.md`; no metadata chunks or archive signature in the icon |

A pass is our reading of OpenAI's pages. The portal's validation and skill scans are the authority and have not been run.

## C4. What was tested, and what could not be

Run on 2026-12-30 with Codex CLI 0.177.4, in a throwaway `CODEX_HOME` and a throwaway marketplace in a temporary folder; no login, no real
configuration touched (`tests/test_codex_plugin.py`, which skips the Codex tests when the CLI is missing):

- `codex plugin marketplace add`, then `codex plugin add cassette-skills-codex@throwaway`, for the folder and again for the folder unzipped from the
  ZIP the checker builds: installs, enabled, the cache holds the eight skills and no MCP file, and `codex mcp list` stays empty.
- `codex app-server` (JSON-RPC over stdio; it needs no login and starts no model): `plugin/read` returns the listing exactly as in the manifest
  (display name, short and long descriptions, starter prompts, privacy and website URLs, the icon bytes) with no MCP server, app or hook;
  `skills/list` returns all eight skills, enabled, named `cassette-skills-codex:<skill>`.
- The skills' text is the Claude edition's at origin/main bc51894 (after pull request 3), checked by a test that compares bodies; the tests for the no-install, no-fetch, no-other-plugin and agreed-writes rules are the Codex counterparts of `test_skills_never_install_fetch_or_suggest_other_plugins` and `test_skills_agree_writes_with_the_user_before_creating_files`.
- The commands and JSON keys that the skills name are the same as the Claude edition's, whose existing tests check them against the real CLI
  (`cassette validate`, `compare`, `split`, `export`, `trace`, with the options and result keys the skills read), and a test keeps the skill text of both
  editions identical.
- The checker against the folder and 100+ deliberate violations (one test per rule), and the ZIP is byte-identical when built twice.

**Could not be run:** the skills headlessly with a model. `codex exec` in the throwaway home stops with "Not logged in. Run `codex login` or set
CODEX_API_KEY", and signing in to an OpenAI account, or copying an existing login into the throwaway home, was out of bounds for this work. So
nothing shows that Codex follows each skill's steps, only that it finds, lists and installs them and that the commands they name exist. Also not
verified: OpenAI's portal validation, its skill scan, the review, how the listing renders, whether a non-partner's `requires_local_executor` is
accepted, and Codex versions other than 0.177.4. To run them for real, with a login: install into a throwaway home as the test does and run
`codex exec` with a prompt such as "Use $cassette-skills-codex:record on design.csv" in a folder holding a design file and with the `cassette`
command on the PATH; repeat for each of the eight skills.

To try it locally before it is listed, make a folder with `.agents/plugins/marketplace.json` that lists `./plugins/cassette-skills-codex` as a
`local` source (see `_marketplace` in `tests/test_codex_plugin.py` for the exact file), add it with `codex plugin marketplace add <folder>`, and
install the plugin from it.

## C5. Listing for `cassette-skills-codex`

**Name:** `cassette-skills-codex`; **display name** Cassette Screen Curation (24 characters). If the portal says the name is taken, rename in
`plugin.json` (and the tests' `EDITION_NAME` follows the folder name; rename the folder too).

**Category:** Data & Analytics. Education & Research is the other reasonable choice; both are on the directory's list. The `interface.category`
value is the dashboard's title, so it can also be changed there.

**Short description (30 characters, the limit):** Curate Perturb-seq screen data

**Long description** (the `interface.longDescription` in `plugin.json`, 1,513 characters of the 4,000 allowed; kept in step with the Claude text,
changed only to say Codex, the `$` skills, that it works on the user's own machine, and that the command-line tool is separate):

> Cassette skills help you check and prepare Perturb-seq and CRISPR screen data with the Cassette command-line tool. They validate screen design
> files line by line, explain what differs between screens (MOI, donor, cell line, protocol) before you pool them, make train, validation and test
> splits that hold out whole perturbations, cell lines or donors, and export a copy of a dataset with a provenance manifest: inputs, checksums,
> software versions, every transformation, and where each metadata value came from (read, inferred, curated, guessed or missing).
>
> There are five skills you call by name ($record, $rewind, $compare, $splice, $dub) and three that Codex uses when they fit (curate-screen,
> compare-screens, fair-benchmark). The plugin is only instructions: it has no server, no code and no hooks. The skills work by running the cassette
> command in your terminal, so the command-line tool must be installed on your computer separately (the package is cassette-bio on PyPI, which needs
> Python 3.11 or newer). If it is missing, a skill stops and says so. Because the skills read and write files on your computer, they work in Codex on
> your own machine, not in a web chat.
>
> It checks metadata and makes splits. It does not analyse expression data, call hits, correct batch effects, or tell you whether a screen is good.
> "Leakage-safe" means whole groups are assigned to exactly one split; it does not know about shared batches, or paralogs and genes in the same
> complex that fall on opposite sides of a split.

**Starter prompts:** "Validate my screen design file with Cassette."; "Can I pool these two Perturb-seq screens?"; "Split my screen so whole perturbations are held out."

**Capabilities:** Read, Write. **Keywords:** perturb-seq, crispr, single-cell, anndata, curation, provenance. **Release notes:** "Initial Codex edition: five commands and three skills that drive the cassette command-line tool."

**Links (paste these into the portal form if it asks):**

| Field | Value |
| --- | --- |
| Website (`websiteURL`) | `https://github.com/arunvenkatadri/cassette` |
| Support (`supportURL`) | `https://github.com/arunvenkatadri/cassette/issues` |
| Privacy policy (`privacyPolicyURL`) | `https://github.com/arunvenkatadri/cassette/blob/main/plugins/cassette-skills-codex/PRIVACY.md` |
| **Terms of service (`termsOfServiceURL`)** | `https://github.com/arunvenkatadri/cassette/blob/main/plugins/cassette-skills-codex/TERMS.md` |

**Terms of service is required by the portal, although the documentation says otherwise.** The pages read on 2026-12-30 say the four listing URLs
are "optional for ZIP uploads, for skills-only plugins" and that "Skills-only metadata validation doesn't require all four URLs". The owner's upload
of the first ZIP was answered with "Terms of service URL is required." The portal is the authority, so the first version of this guide was wrong on
this point. The field is `interface.termsOfServiceURL` (`extensions.com.openai.interface` in the portable manifest; checked again against the
pages on the day of the fix: the field name is unchanged, and `plugin_terms_of_service_url_*` are the only error codes for it, all about type, emptiness,
HTTPS and length, none about it being missing). Do not assume the website, support and privacy fields are all that the form checks: the form may
require other fields the pages call optional, so read its list of missing items in full before each re-upload. The page is `TERMS.md` in the plugin
folder; both it and the privacy page point at `main`, so they must be merged before they resolve and before submitting.

**Developer name:** the manifest says "Cassette contributors"; the directory replaces it with the verified identity's name (expect the
`developer_name_defaulted` notice). **Icon:** as in Part 1, the owner's design, 1024 px; the pages ask for a square image of at least 48 px
and at most 4096 px and mention no restriction like the Claude portal's "first save only" (they do not rule one out either); check how it looks at small size in the portal.
**Countries:** not set, which leaves availability at the portal's default; add `publication.countries` to restrict.

## C6. Answers to the form's questions

The pages describe the form's parts but not its attestation text, so these are answers to what is documented, plus the data questions the
Claude form asked in case this one does too. The text of "the required policy attestations" shown at **Submit for review** is not published; read
it in the portal and answer from the facts here.

- **Developer identity:** pick the verified identity that owns the GitHub repository. Needs individual or business verification in
  <https://platform.openai.com/settings/organization/general> first.
- **Plugin type:** **Skills only**, uploading the ZIP. No MCP server, so no URL, authentication, domain challenge, test cases, demo
  recording or reviewer credentials.
- **Does it need to run on the user's computer?** Yes: `requires_local_executor: true`, shown as **Desktop only**. See C1 for what to do if the field is refused.
- **Does the plugin process personal data?** Only if the user's own files contain it (donor identifiers, for example). The plugin is instructions;
  the Cassette command-line tool reads those files on the user's machine, and what it prints is read by Codex as part of the conversation. The
  plugin stores and transmits nothing itself.
- **Data collected, purposes, recipients, retention, controls (guideline 4.1):** none collected by the plugin; no recipients; no retention (files
  the commands write stay where the user put them); the user controls everything by choosing which files to point it at. This is the text of `PRIVACY.md`.
- **Does it send data to other services?** No. The plugin makes no network requests, and Cassette makes none when it runs these subcommands.
- **Restricted data (4.2b):** none requested: no payment data, health records, government identifiers or credentials.
- **Commerce:** none (`review.commerce` is not set; no prices, subscriptions or links to purchases in the text).
- **Terms of service:** `TERMS.md`: free open-source instructions under Apache-2.0, provided as is as sections 7 and 8 of the licence state, no hosted
  service, no account, no fees, nothing collected (see `PRIVACY.md`), the user is responsible for the files they run it on, support best effort through
  GitHub issues. It names no company, no governing law and no contact address, and promises nothing beyond the licence.
- **Under 18 / audience:** not directed at children; suitable for a general audience.
- **Credentials, hooks, background processes, MCP servers, scripts:** none.
- **Files and sandbox:** the commands read and write any local path they are given, with the user's permissions. `export` and `upgrade` refuse
  to replace an existing output unless `--force` is given, and the skills ask first. Codex's own approvals and sandbox apply to the commands.
- **Is it endorsed by OpenAI?** No, and the text does not say so.
- **What it does not do:** as in Part 1, section 3 (no analysis of expression data, no hit calling, no batch correction; "leakage-safe" is whole groups only;
  no experiment-proposer claims; not the MCP server).
- **Instruction following (OpenAI skills page):** the skills were written and tested with Claude models. They state their steps and what to
  report, and tell the model to stop and not improvise when the tool is missing, but they were not tuned or tested against OpenAI models, and
  nothing here shows how a Codex model follows them (see C4).

## C7. Steps for the owner in the portal

1. Merge the pull request that adds `plugins/cassette-skills-codex`, so the privacy URL and the repository carry it.
2. Build the ZIP: `uv run python scripts/check_codex_bundle.py plugins/cassette-skills-codex --zip cassette-skills-codex.zip`. It prints
   `no findings` and `wrote ...`. The bytes are the same every time for the same folder.
3. Complete individual or business verification at <https://platform.openai.com/settings/organization/general>. Check that the account that will
   submit is an organisation owner or has **Apps Management Write**.
4. Open <https://platform.openai.com/plugins> and choose **Upload new or existing plugin** (older wording: **Create plugin**, then **Skills only**).
   Choose the verified developer identity, then **Upload plugin** with the ZIP.
5. On the plugin page open **Metadata & Skills**. Expect notices for `developer_name_defaulted` and possibly `manifest_normalized`. If an error
   says `requires_local_executor` is not allowed, follow C1 (the open question) before changing anything, and send me the exact text.
   **Copy issues** gives a findings list to send back. A corrected package is a new ZIP with a new version if the old one was published.
6. Wait for the skill scans (up to 2 hours). Fix every finding by editing the folder, re-running step 2 and using **Upload plugin to fix issues**.
7. Check the listing fields against C5, and **Review information** for anything the portal wants that the package does not provide.
8. **Submit for review** and answer the attestations (C6). Feedback comes by email. When approved, **Publish plugin** when you choose.
9. **Re-uploading after a fix, before anything is published** (for example the missing terms URL): rebuild the ZIP (step 2) from the merged `main` and
   use **Upload plugin to fix issues** on the same draft. The pages require a new `version` only for a *new release* of a published plugin
   (`plugin_version_unchanged`: "reusing the published version requires confirmation"); for a draft that was never published, the fix flow
   mentions no version rule, so the version stays 0.1.1. If the portal does ask you to confirm the same version, confirm it. A version bump would
   also have to match the package version in every manifest (a test enforces it), so it is a release, not a Codex-only change.
10. Later versions: raise `version` in `plugin.json` (the portal refuses a reused version without confirmation), re-run step 2, and upload a new ZIP
   to the same plugin. Changing skills or metadata always needs a new ZIP and review.

## C8. If the directory is not possible

The edition still works for anyone who installs it themselves in Codex (local marketplace, as in C4), and the full plugin `plugins/cassette`
(with its local MCP server) keeps working in Codex from this repository. Neither is affected by the directory's decision.

## C9. Sources

All read on 2026-12-30 (Markdown versions of the pages, by appending `.md` to the URL):
[Upload and submit your plugin](https://developers.openai.com/plugins/deploy/submission),
[Plugin submission errors](https://developers.openai.com/plugins/deploy/submission-errors),
[Submit desktop-only plugins](https://developers.openai.com/plugins/deploy/desktop-only),
[Submit your Claude Code plugin to OpenAI](https://developers.openai.com/plugins/guides/submit-claude-plugin),
[Plugin guidelines](https://developers.openai.com/plugins/plugin-guidelines),
[Package your plugin](https://developers.openai.com/plugins/build/plugins) (the same text as
[Codex: package your plugin](https://developers.openai.com/codex/plugins/build)),
[Build skills](https://developers.openai.com/plugins/build/skills),
[Security & Privacy](https://developers.openai.com/plugins/guides/security-privacy) and the
[plugin docs index](https://developers.openai.com/plugins/llms.txt).

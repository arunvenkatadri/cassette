# Cassette

Cassette is an open-source tool for curating perturbation-screen data (Perturb-seq and CRISPR screens).
It gives you:

- **A versioned screen design schema (v2).** Columns for guides (including dual-guide vectors), targets
  (combinations as a list), targeted element (TSS/promoter), perturbation and control type, MOI (a number
  or `low`/`high`) or dose, timepoint, cell line and cell type, donor, replicate, plate/well, pool, 10x GEM
  well, sequencing run and per-cell guide-assignment QC. Designs load from CSV or TSV; v1 files still load.
- **Per-field provenance.** For every field, whether its values were read from the file, inferred,
  curated from the paper, guessed or are missing. It travels through validate, compare and export.
- **A validator.** It reports errors line by line, flags metadata that models need but the file lacks
  and warns when a key value is a guess.
- **Comparability notes.** Given two or more screens (`.h5ad` or design files), it says in plain
  language what is shared and what differs, and when a compared value is a guess.
- **Leakage-safe splits.** Train/val/test splits hold out whole perturbations, cell lines or donors.
- **Export with provenance.** It writes `.h5ad` or `.parquet` alongside a JSON manifest of inputs,
  checksums, software versions and transformations. It can also trace a file back through that manifest.
- **An MCP server** (stdio), so Claude Code, Codex and other agents can drive all of the above.

Status: prototype (0.1.1). The API and the schema may change.

Single-cell IO goes through [anndata](https://anndata.readthedocs.io) and [scanpy](https://scanpy.readthedocs.io).
Cassette does not reimplement them. Storage sits behind a small interface (`cassette.storage.ArtifactStore`),
so Cassette can later run alongside [LaminDB](https://lamin.ai) rather than compete with it.

## Install

Requires Python 3.11+.

Install from [PyPI](https://pypi.org/project/cassette-bio/). The distribution is called `cassette-bio`; the import name and the command are both `cassette`:

```bash
pip install cassette-bio
# or with uv, which puts `cassette` on your PATH:
uv tool install cassette-bio
# or run it once without installing:
uvx --from cassette-bio cassette --help
# or from a checkout, for development:
git clone https://github.com/arunvenkatadri/cassette.git
cd cassette
uv sync                           # creates .venv with dev dependencies
uv run cassette --help
```

If you want the Cassette skills in Codex, the recommended route is the listing in OpenAI's plugin directory (see [Codex plugin](#codex-plugin)).
It is the skills-only edition, so you still install the `cassette` command-line tool from PyPI (`cassette-bio`) with one of the commands above.

The wheel and source archive of each release are also attached to its
[GitHub release](https://github.com/arunvenkatadri/cassette/releases), and a release tag can be installed straight from GitHub with
`pip install "git+https://github.com/arunvenkatadri/cassette@v<version>"` (needs `git`).

**Platforms:** CI runs on Linux with Python 3.11 to 3.13, and it was also run on Apple-silicon macOS. On Intel (x86_64) macOS the install
usually fails, because `llvmlite` (a dependency of scanpy via numba) publishes no wheels for it and has to be built from source. Windows
is untested, and the Codex plugin's MCP config needs `sh`.

**Name:** the distribution is called `cassette-bio` because the name `cassette` on PyPI belongs to an unrelated package (an HTTP
record/replay library) that installs a module with the same import name, so do not install both in one environment.

## Design files

Design files are CSV or TSV with a header. Column names are case-insensitive and common synonyms work
(`sgRNA`, `gene`, `cell line`, `gemgroup`, `celltype`, `num_features`, ...). Run `cassette schema` for the
full list. Only `guide_id`, `targets` (or the v1 `target_gene`) and `perturbation_type` are required.

```csv
schema_version,guide_id,guides,targets,target_element,perturbation_type,control_type,moi,timepoint,cell_line,cell_type,replicate,gem_well,sequencing_run_id,protocol
2,GATA1_P1,GATA1_a;GATA1_b,GATA1,P1,CRISPRi,,low,7d,WTC11,iPSC-induced neuron,1,gem1,RUN01,10x 3p v3 CROP-seq
2,KLF1_SET,KLF1_a;SET_a,KLF1;SET,,CRISPRi,,low,7d,WTC11,iPSC-induced neuron,1,gem2,RUN01,10x 3p v3 CROP-seq
2,SAFE_1,AAVS1_a;AAVS1_b,AAVS1,,CRISPRi,safe_targeting,low,7d,WTC11,iPSC-induced neuron,2,gem3,RUN02,10x 3p v3 CROP-seq
```

`tests/data/dual_guide_v2_design.csv` is a complete example, with its provenance sidecar.

- `schema_version`: `2`, the same on every row. A file without the column is schema v1 (see below).
- `guide_id`: the reagent, i.e. one guide, one dual-guide vector or one compound. `guides` lists the
  individual guides it carries, separated by `;` (`|` is also read, as Replogle 2022 writes pairs).
- `targets`: the targeted gene(s) or one control label. Several genes make a combinatorial
  perturbation: `KLF1;SET`. A control in a dual-guide slot is not a target.
- `target_element`: which element of the gene a guide targets, e.g. the `P1`/`P2`/`P1P2` TSS, a
  transcript or an enhancer. Two elements of one gene stay one perturbation for splits.
- `perturbation_type`: one of `crispr_ko`, `crispri`, `crispra`, `base_edit`, `prime_edit`, `shrna`,
  `sirna`, `orf_overexpression`, `compound` or `control`. Aliases such as `CRISPRi`, `knockout` and
  `drug` are accepted. A bare `CRISPR` or `Cas9` is rejected as ambiguous: scPerturb, for one, uses
  `CRISPR` for knockout, CRISPRi and CRISPRa screens alike.
- `control_type`: `non_targeting`, `safe_targeting` (cuts a neutral locus, e.g. intergenic or AAVS1) or
  `other`. It is inferred from labels such as `non-targeting` or `intergenic` when blank. Setting it
  marks the row as a control even when the target is a gene such as `AAVS1`.
- `moi`: a number, or `low`/`high` when the source gives no number.
- `timepoint`: `48h`, `7d`, `90min` or `2w`, stored as hours. A bare number is read as hours.
- `cell_line` is the line (`WTC11`); `cell_type` is the cell type or differentiation state
  (`iPSC-induced neuron`).
- `replicate`: a biological replicate, `2` or `rep2`. `gem_well`: the 10x lane / GEM well / gem group.
  `sequencing_run_id`: the run or flowcell. The three are separate on purpose; a `gem_well` also
  satisfies the validator's need for a batch unit. `well`: normalised to `A01`.
- Per-cell guide-assignment QC, for cell-level tables or design rows split by call:
  `guide_assignment` (`single`, `multiplet`, `unassigned`, `low_confidence`), `n_guides_detected`
  (Cell Ranger's `num_features`; it fills `guide_assignment` when that is blank) and `guide_confidence` (0-1).
- Controls: rows with `perturbation_type=control`, a `control_type`, or a control target
  (`non-targeting`, `safe-targeting`, `intergenic`, `DMSO`, ...).
- Extra columns are kept as additional metadata.

### Per-field provenance

Every field value has a status: `read` (from the data file), `inferred` (derived from something in the
file whose meaning had to be interpreted), `curated` (taken from the paper or another primary source),
`guessed` (not confirmed from a primary source), `missing` or `not_applicable`. Record it in either place:

- per column, in a sidecar next to the design (`screen.csv` -> `screen.fields.json`):
  `{"schema_version": 2, "fields": {"timepoint": {"status": "guessed", "source": "pertpy docs", "note": "..."}}}`
- per row, in a `<field>_provenance` column (e.g. `timepoint_provenance`), which overrides the sidecar.

Without either, a value present in the file is `read` and a blank is `missing`. `validate` reports the
counts per field and warns when a required or model-relevant value is guessed. `compare` adds a caution
to any note whose value is a guess. `export` writes the provenance into the manifest (with a
`guessed_fields` list) and, for `.h5ad`, into `uns["cassette"]`, and `trace` shows it.

### Schema versions and upgrading v1 files

v1 files (no `schema_version` column) still load. They are upgraded in memory and `validate` says so.
In v1, combinations were written into `target_gene` as `A+B` (also `A;B`, `A|B`, and `A_B` as
scPerturb writes it, e.g. `SET_KLF1`); that convention is still read, with an info note.
`cassette upgrade` writes a v2 copy and never touches the input. It also refuses to replace an existing output (or sidecar) unless you
pass `--force`:

```bash
$ cassette upgrade norman_v1.csv         # -> norman_v1.v2.csv (+ .fields.json if norman_v1.fields.json exists)
Upgraded norman_v1.csv (schema v1) -> norman_v1.v2.csv (v2)
  - renamed target_gene to targets
  - 1 row(s): v1 combination labels (SET_KLF1) became target lists
  - 1 control row(s): control_type inferred from the target label
  - schema_version set to 2
```

For `.h5ad` files Cassette reads `obs` and maps scPerturb-style names (`perturbation`, `time`,
`donor`, `celltype`, `gemgroup`, ...) onto the same schema. Dataset-wide values such as `protocol` or
`cell_line` can also live in `adata.uns["cassette"]` or in top-level `adata.uns`, and so can field
provenance (`adata.uns["cassette"]["field_provenance"]`, which `export` writes).

The example files in `tests/data/` are small synthetic designs you can try the commands on. They are in the repository (and the
source distribution), not in the installed wheel: clone the repository, or copy them from there.

## CLI

```bash
# 1. Validate: errors and warnings are reported with file line numbers (header = line 1)
$ cassette validate tests/data/broken_design.tsv
tests/data/broken_design.tsv: INVALID - 6 rows, 6 error(s), 2 warning(s)
  INFO    line 1: no donor_id column; fine for cell lines, required for primary cells
  WARNING line 1 [sequencing_run_id]: column absent; models need it: needed to model or correct batch effects
  ERROR   line 3 [guide_id]: required value is missing
  ERROR   line 4 [perturbation_type]: unknown perturbation type; expected one of: crispr_ko, ... (got 'crispr_magic')
  ERROR   line 5 [moi]: Input should be greater than or equal to 0 (got '-1')
  ...
  WARNING line 7: missing metadata models need: timepoint
```

The exit code is 0 when the file is valid and 1 when it has errors. With `--strict`, warnings also
return 1. Add `--json` for machine-readable output. The report ends with the fields whose values were
not simply read from the file:

```bash
$ cassette validate tests/data/dual_guide_v2_design.csv
...
  WARNING line 1 [timepoint]: value is a guess on 9 of 9 rows (secondary source, not checked against the paper): ...
  Field provenance (values not simply read from the file):
    moi: curated - paper: transduced at low MOI, no number given
    timepoint: guessed - secondary source, not checked against the paper
    ...
```

```bash
# 2. Compare two or more screens (design files and/or .h5ad)
$ cassette compare tests/data/k562_crispri_design.csv tests/data/rpe1_ko_design.tsv
- Cell line differs: k562_crispri_design uses K562; rpe1_ko_design uses RPE1. Perturbation effects are context-specific ...
- MOI differs: k562_crispri_design uses 0.3; rpe1_ko_design uses 5. Higher MOI means more multiply-infected cells ...
- Timepoint differs: k562_crispri_design uses 7 d; rpe1_ko_design uses 4 d. ...
- 3 of 8 targeted genes are perturbed in every screen (Jaccard 0.375); only these support a direct per-gene comparison.

# 3. Leakage-safe splits: each perturbation / cell line / donor lands in exactly one split
$ cassette split tests/data/k562_crispri_design.csv --by perturbation --test 0.34 --val 0.17 -o split.csv
Held out by perturbation (column 'target_gene'), seed 0
  train       3 groups,     16 rows: GATA1, KLF1, TAL1
  val         1 groups,      4 rows: SPI1
  test        2 groups,      8 rows: MYC, TP53
  controls    1 labels assigned to train: non-targeting
  leakage check: passed (every group is in exactly one split)

# 4. Export with a provenance manifest (optionally adding a `split` column)
$ cassette export screen.h5ad curated.h5ad --split-by donor --test 0.25
Wrote curated.h5ad
Wrote curated.h5ad.provenance.json

# 5. Trace an exported file back to its inputs, re-checking every checksum
$ cassette trace curated.h5ad
```

Splits hold out whole groups. `--by perturbation` uses `target_gene`, so all guides for a gene go
together. `--by cell_line` uses `cell_line` and `--by donor` uses `donor_id`. Group order is shuffled
with `--seed`. When you hold out perturbations, control guides go to `train`, or to no split with
`--controls exclude`. Rows with no value for the holdout column are rejected rather than guessed.

Combinatorial targets (`KLF1+SET`) are held out by gene by default (`--combos components`). Each
label goes to the most held-out split among its genes, so every gene dealt to val/test never appears
in a train label. The test split can then be larger than asked for. `--combos label` holds out whole
labels instead, which tests unseen combinations of seen genes. The split also warns when the
held-out rows are far from the requested fraction, and when a held-out cell line or donor differs
completely from train in protocol, modality, timepoint, pool or MOI.

The leakage check verifies that every held-out group is in exactly one split (and, for combinations, that no held-out gene appears in
a train label). It does not know about shared batches, paralogs or genes in the same complex on opposite sides of a split; the split
warns about a few of these (protocol, modality, timepoint, pool, MOI) and the `fair-benchmark` skill lists the rest.

`cassette validate` collapses a missing-metadata warning repeated on more than 10 rows into a
single line with line ranges.

`cassette export` likewise refuses to replace an existing output or manifest unless you pass `--force` (`overwrite=True` in Python and the MCP tools).

`.h5ad` exports keep the full AnnData object. `.parquet` exports write the cell or row metadata table.
The manifest (`<output>.provenance.json`) records:

```json
{
  "tool": "cassette",
  "created_at": "...",
  "inputs": [{"path": "...", "kind": "design", "sha256": "...", "bytes": 2397}],
  "outputs": [{"path": "...", "format": "h5ad", "sha256": "...", "uri": "..."}],
  "transformations": [{"step": "validate_design", "schema_version": 1, "...": "..."}, {"step": "upgrade_schema", "from_version": 1, "to_version": 2}, {"step": "make_splits", "holdout_by": "perturbation", "seed": 0, "leakage_check": "passed"}, {"step": "write", "format": "h5ad"}],
  "schema_version": 2,
  "field_provenance": {"timepoint": {"status": "guessed", "counts": {"guessed": 28}, "source": "..."}, "...": {}},
  "guessed_fields": {"timepoint": "..."},
  "versions": {"python": "3.11.13", "cassette-bio": "0.1.0", "anndata": "...", "scanpy": "...", "pandas": "..."}
}
```

## MCP server

`cassette mcp` (or `cassette-mcp`) runs an MCP server over stdio. It uses the official Python MCP SDK.
Tools:

| Tool | What it does |
| --- | --- |
| `validate_design(path)` | Line-by-line validation report, counts of missing model metadata, schema version and per-field provenance |
| `compare_screens(paths, names?)` | Shared and differing variables with their provenance, gene overlap, guide-assignment QC and plain-language notes |
| `make_splits(path, holdout_by, test_fraction, val_fraction, seed, output_path?)` | Leakage-safe split summary, optionally writing per-row assignments |
| `export(input_path, output_path, holdout_by?, ...)` | Writes `.h5ad`/`.parquet` and its provenance manifest |
| `trace_provenance(path)` | Lineage of an exported file with checksum status and field provenance |
| `upgrade_design(path, output_path?)` | Writes a schema-v2 copy of a v1 design file (and its provenance sidecar) |

Paths are resolved relative to the server's working directory.

**Claude Code** (from a checkout):

```bash
claude mcp add cassette -- uv run --directory /path/to/cassette cassette mcp
# or, straight from PyPI:
claude mcp add cassette -- uvx --from cassette-bio cassette mcp
```

**Codex**: install the plugin (see [Codex plugin](#codex-plugin)), or add the server by hand to `~/.codex/config.toml`:

```toml
[mcp_servers.cassette]
command = "uvx"
args = ["--from", "cassette-bio", "cassette", "mcp"]
# from a checkout: command = "uv", args = ["run", "--directory", "/path/to/cassette", "cassette", "mcp"]
```

## Claude Code plugins

The repository is also a plugin marketplace for Claude Code and [Codex](#codex-plugin), and it offers **two** plugins with the same five
tape-named commands and three skills. Pick one:

| | `cassette-skills` | `cassette` |
| --- | --- | --- |
| What it is | Instructions only: no server, no code, no hooks | The same skills plus a local MCP server (six tools) |
| How it works | Claude runs the `cassette` command line in your terminal | Claude calls the MCP tools |
| You need | The `cassette` command installed separately (see [Install](#install)) | [uv](https://docs.astral.sh/uv/); the first start downloads the package from PyPI |
| Commands | `/cassette-skills:record` and so on | `/cassette:record` and so on |
| Listed in the Claude plugin directory | Submitted for listing (see [docs/directory-submission.md](docs/directory-submission.md)) | No: the directory accepts local servers only from Verified organisations |
| Works in Codex | Yes (Codex reads the same manifest and marketplace) | Yes, with its own launcher |

`cassette-skills` is the lighter and more transparent one: you can read everything it does in its Markdown files, and the commands it runs
are ordinary `cassette` calls that Claude Code asks you to approve. `cassette` gives Claude structured tool calls to the same code instead
(the server returns the JSON that the command line prints with `--json`). Both read the same files and write only what you ask for.

The commands are skills that run only when you call them by name, as `/cassette-skills:<name>` or `/cassette:<name>` in Claude Code and
`$cassette:<name>` in Codex. In the table, replace `cassette` with the plugin you installed:

| Command | What it does |
| --- | --- |
| `/cassette:record <design>` | Validate a screen design file and report problems line by line |
| `/cassette:rewind <file>` | Trace an exported dataset back to its inputs and provenance, re-checking checksums |
| `/cassette:compare <a> <b> ...` | Write a comparability note for two or more screens |
| `/cassette:splice <input> <perturbation\|cell_line\|donor>` | Make leakage-safe train/test splits |
| `/cassette:dub <input> <output>` | Export a dataset copy (`.h5ad`/`.parquet`) with its provenance manifest |

Skills, which Claude uses on its own when relevant or which you can call by name:

- `curate-screen` takes you from a raw design file to a validated design.
- `compare-screens` decides whether screens can be pooled. It always surfaces comparability warnings
  and never pools silently when MOI, donor, cell line or protocol differ.
- `fair-benchmark` sets up leakage-safe splits and explains the choice.

**Install from this repository's marketplace:**

```bash
claude plugin marketplace add arunvenkatadri/cassette     # or a local clone: ./path/to/cassette
claude plugin install cassette-skills@cassette            # or: claude plugin install cassette@cassette
# or inside a session:
#   /plugin install cassette-skills --marketplace arunvenkatadri/cassette
```

`cassette-skills` checks that the `cassette` command exists before it does anything else, and if it does not, it sends you to the
[PyPI page](https://pypi.org/project/cassette-bio/) instead of running anything. It does not install the command for you.

The full `cassette` plugin starts its server with `uvx --from "${CASSETTE_SOURCE:-cassette-bio==0.1.1}" cassette mcp`: uv downloads the
package and its dependencies (scanpy, pandas and others) from PyPI on the first start, which can take a while, and later starts reuse
uv's cache. To run a local checkout or another version, set `CASSETTE_SOURCE` before starting Claude Code (it takes anything `uvx --from` takes: a
path, a wheel, `cassette-bio==<version>` or a git URL):

```bash
export CASSETTE_SOURCE=/path/to/cassette
# Build the env once. Repeat after changing the source, because uvx caches its environment.
# A cold build can take longer than Claude Code waits for an MCP server to start.
uvx --refresh-package cassette-bio --from "$CASSETTE_SOURCE" cassette --version
claude
```

What each plugin runs, fetches and touches is listed in its README ([cassette](plugins/cassette/README.md),
[cassette-skills](plugins/cassette-skills/README.md)).

**Try them without installing:** `claude --plugin-dir ./plugins/cassette-skills` or `claude --plugin-dir ./plugins/cassette`. Check them with
`claude plugin validate .` and, for the server, `claude mcp list` (it should show `plugin:cassette:cassette ... ✔ Connected`).

## Codex plugin

### Recommended: install from the Codex plugin directory

The Cassette skills are published in OpenAI's plugin directory as **Cassette Screen Curation**:
<https://chatgpt.com/plugins/plugins_6b355f5d23948191bdb1fb42bd52c5a6>. Install them from that page. This is the **skills-only edition**
(`plugins/cassette-skills-codex/` in this repository): Markdown instructions only, with no MCP server and no code. Its skills run the
`cassette` command line on your own machine, so the listing is marked as needing a local computer, and **the `cassette` command-line tool is
not included: install it separately from PyPI as [`cassette-bio`](https://pypi.org/project/cassette-bio/)** (for example `uv tool install cassette-bio`; see
[Install](#install)). Without it every skill stops at its first check and points you to the PyPI page. In this edition you call the commands
as `$cassette-skills-codex:record`, `$cassette-skills-codex:rewind` and so on; the table in the next section lists the same commands for the
full plugin, as `$cassette:<name>`.

### Alternative: install the full plugin, with its local MCP server, from GitHub

The same `plugins/cassette/` folder is also a [Codex plugin](https://developers.openai.com/codex/plugins/build). `cassette-skills` installs in
Codex too (`codex plugin add cassette-skills@cassette`; Codex reads the Claude-compatible manifest), and its skills call the `cassette` command line.
Codex reads `.codex-plugin/plugin.json` and `.codex.mcp.json`. Claude Code reads `.claude-plugin/` and
`.mcp.json`. Both tools share `skills/`, and both start the same `cassette mcp` server. Codex has no
plugin slash commands ([custom prompts are deprecated in favour of skills](https://developers.openai.com/codex/custom-prompts)),
so each tape command is a skill. Its `agents/openai.yaml` turns off implicit use, so it runs only when
you name it:

| In Codex | What it does |
| --- | --- |
| `$cassette:record <design>` | Validate a screen design file and report problems line by line |
| `$cassette:rewind <file>` | Trace an exported dataset back to its inputs, re-checking checksums |
| `$cassette:compare <a> <b> ...` | Write a comparability note for two or more screens |
| `$cassette:splice <input> <perturbation\|cell_line\|donor>` | Make leakage-safe train/test splits |
| `$cassette:dub <input> <output>` | Export a dataset copy with its provenance manifest |

Codex picks `$cassette:curate-screen`, `$cassette:compare-screens` and `$cassette:fair-benchmark` on its
own when they are relevant, and you can also call them by name. Type `/skills` in Codex to see them all.

The directory edition, `plugins/cassette-skills-codex/`, is not in this repository's marketplace: a `.agents/plugins/marketplace.json` would hide
the other two plugins from Codex. Notes on its submission are in [docs/directory-submission.md](docs/directory-submission.md), Part 2.

**Install from a clone of this repository.** Codex reads the marketplace in `.claude-plugin/marketplace.json`:

```bash
codex plugin marketplace add ./path/to/cassette    # the repo root
codex plugin add cassette@cassette
codex mcp list                                     # should list `cassette` (command `sh`)
```

You can also install from inside a session: run `/plugins` in `codex` and pick Cassette. To install straight
from GitHub, use `codex plugin marketplace add arunvenkatadri/cassette` instead of the local path. Installing
copies the plugin to `~/.codex/plugins/cache/cassette/cassette/<version>/` and adds
`[plugins."cassette@cassette"] enabled = true` to `~/.codex/config.toml`. Codex runs from that copy,
so after you change the plugin, run `codex plugin remove cassette@cassette` and then add it again.

The Codex config starts the server with `uvx --from "${CASSETTE_SOURCE:-cassette-bio==0.1.1}" cassette mcp`.
Codex does not expand variables in MCP args, so the Codex config wraps the command in `sh -c` (macOS and
Linux). It also passes `CASSETTE_SOURCE` through with `env_vars`. To use a local checkout instead of the
pinned release (`cassette-bio==0.1.1`):

```bash
export CASSETTE_SOURCE=/path/to/cassette
uvx --refresh-package cassette-bio --from "$CASSETTE_SOURCE" cassette --version   # build the env once
codex
```

Codex asks before each MCP tool call. To let it run the read-only tools without asking, add this to
`~/.codex/config.toml`, or to `.codex/config.toml` in a trusted project:

```toml
[plugins."cassette@cassette".mcp_servers.cassette.tools.validate_design]
approval_mode = "approve"
[plugins."cassette@cassette".mcp_servers.cassette.tools.compare_screens]
approval_mode = "approve"
[plugins."cassette@cassette".mcp_servers.cassette.tools.trace_provenance]
approval_mode = "approve"
```

(`upgrade_design` writes a file, so it is left out of this list.)

**AGENTS.md.** A plugin cannot ship `AGENTS.md`. To make Codex use Cassette in a project without being
asked, paste the snippet from [AGENTS.md](https://github.com/arunvenkatadri/cassette/blob/main/AGENTS.md#using-cassette-from-codex-in-another-project) into
that project's `AGENTS.md`. This repository's own `AGENTS.md` tells agents how to work on Cassette and
how to keep the shared plugin working in both tools.

**Try it without touching your Codex config.** Use a throwaway `CODEX_HOME`. Tested with codex-cli 0.177.4:

```bash
export CODEX_HOME=$(mktemp -d) CASSETTE_SOURCE=$PWD
cp ~/.codex/auth.json "$CODEX_HOME/"                 # reuse your login
codex plugin marketplace add . && codex plugin add cassette@cassette
# codex exec cannot answer approval prompts, so pre-approve the tool in the throwaway config
printf '[plugins."cassette@cassette".mcp_servers.cassette.tools.validate_design]\napproval_mode = "approve"\n' >> "$CODEX_HOME/config.toml"
codex exec '$cassette:record tests/data/broken_design.tsv'
```

Docs used for this integration (checked December 2026; several now redirect to learn.chatgpt.com):
[Build plugins](https://developers.openai.com/codex/plugins/build),
[Plugins](https://developers.openai.com/codex/plugins),
[Skills](https://developers.openai.com/codex/skills),
[MCP](https://developers.openai.com/codex/mcp),
[AGENTS.md](https://developers.openai.com/codex/guides/agents-md),
[Custom prompts (deprecated)](https://developers.openai.com/codex/custom-prompts).

## Python API

```python
from cassette import validate_design, compare_screens, make_splits, export, upgrade_design

report = validate_design("design.csv")
print(report.to_text())
print(report.field_provenance["timepoint"])      # {'status': 'guessed', 'counts': {...}, 'source': ...}
upgrade_design("old_v1.csv", "new_v2.csv")

print(compare_screens(["screen_a.h5ad", "screen_b.h5ad"]).to_text())

split = make_splits("screen_a.h5ad", holdout_by="donor", test_fraction=0.25, seed=0)
split.write("split.parquet")

export("screen_a.h5ad", "curated.h5ad", holdout_by="perturbation")
```

### Storage and LaminDB

`export` reads inputs and saves outputs only through an `ArtifactStore`:

```python
class ArtifactStore(Protocol):
    def local_path(self, uri) -> Path: ...           # materialise an input for reading
    def save(self, local_file: Path, key) -> str: ... # persist a finished file, return its URI
```

`LocalStore` is the default. A LaminDB-backed store could implement `save` as
`ln.Artifact(local_file, key=key).save()` and return the artifact's URI. Cassette's manifest would
then sit alongside Lamin's own lineage.

## Development

```bash
uv sync
uv run pytest
```

The tests use small synthetic fixtures (`tests/data/` and AnnData objects built in `tests/conftest.py`).
They download nothing. The project name lives in one place, `src/cassette/_name.py`.


## Experiment proposer (`cassette propose`)

`src/cassette/propose/` is a separate, experimental package for a retrospective test of model-guided experiment
selection on pair screens: `cassette propose prepare` (h5ad to pair table), `cassette propose benchmark` (replay the
loop and compare random, greedy-on-singles, GP exploit and GP+UCB) and `cassette propose suggest` (next batch from a
table and the pairs already tested). On Norman 2019 the model-guided proposer did not beat the greedy baseline; see
`results/propose/README.md`, reproduced by `scripts/run_propose_benchmark.py`.

A second benchmark, `cassette propose benchmark-genes`, tests "which gene to perturb next" on the Replogle 2022 K562
essential screen (about 2,000 single-gene knockdowns); results and caveats are in `results/propose/README.md`
(`scripts/run_propose_genes_benchmark.py`).

A third benchmark, `cassette propose benchmark-knowledge`, repeats the Replogle run with public prior knowledge (GO, Complex
Portal, STRING, Reactome, DepMap, GenePT) as features, plus knowledge-only rules as the fair "cheap heuristic" comparison. Knowledge closes about
60% of the random-to-oracle gap in enrichment at 500 experiments (random 1.04x, best model without knowledge 1.43x, with knowledge 2.34x,
oracle 3.23x; 39% of the gap in AUC), most of it through DepMap essentiality; the model beats the best
knowledge-only rule by +0.057 AUC, but ridge regression on the same features gets most of that, revealed-profile features and uncertainty add nothing,
and no acquisition beats random for predicting untested genes. All of this is one K562 essential-gene screen, whose pool of genes was itself chosen
for being essential, with an effect-magnitude objective; it is not shown to hold elsewhere (see the caveats in `docs/proposer-findings.md`). Sources, licences and checksums are pinned in `scripts/fetch_knowledge_sources.py`
(`fetch_knowledge_sources.py`, `build_knowledge_base.py`, `run_propose_knowledge_benchmark.py`, `run_knowledge_controls.py`); results and the circularity audit are
in `results/propose/README.md`.

**Bring your own proposer.** `cassette propose replay` (and `cassette.propose.harness.evaluate`) runs any object with
`propose(view, k, rng)` against the same replay loop, leakage check, tables, intervals and plot, on the built-in screens or on your own
Cassette design file plus raw-count h5ad (single-target designs). See [docs/proposer-harness.md](https://github.com/arunvenkatadri/cassette/blob/main/docs/proposer-harness.md) for the interface and a
worked example, and [docs/proposer-findings.md](https://github.com/arunvenkatadri/cassette/blob/main/docs/proposer-findings.md) for what the three benchmarks found, negative results included.

## Data and licence

Cassette is licensed under Apache-2.0 (see [LICENSE](https://github.com/arunvenkatadri/cassette/blob/main/LICENSE) and [NOTICE](https://github.com/arunvenkatadri/cassette/blob/main/NOTICE)). The benchmark scripts download public screens
and knowledge sources (scPerturb, Gene Ontology, STRING, Reactome, Complex Portal, DepMap, GenePT) that have their own licences; none of them
is stored in this repository or in the package. Licences, versions and the citations to give when you use them are in
[docs/data-sources.md](https://github.com/arunvenkatadri/cassette/blob/main/docs/data-sources.md).

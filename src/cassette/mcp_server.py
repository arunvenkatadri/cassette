"""MCP server (stdio) exposing Cassette's curation tools to agents.

Run with ``cassette mcp`` or ``cassette-mcp``. Tools return JSON-serialisable
dicts; paths are resolved relative to the server's working directory.
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from . import __version__
from ._name import DISPLAY_NAME, NAME

mcp = MCPServer(
    NAME,
    version=__version__,
    instructions=(
        f"{DISPLAY_NAME} curates perturbation-screen (Perturb-seq / CRISPR screen) data. "
        "Start with validate_design on a design CSV/TSV (upgrade_design writes a schema-v2 copy of a v1 file), "
        "use compare_screens before pooling "
        "screens, make_splits for leakage-safe train/test splits, and export to write "
        ".h5ad/.parquet with a provenance manifest."
    ),
)


def _error(exc: Exception) -> dict[str, Any]:
    return {"ok": False, "error": type(exc).__name__, "message": str(exc)}


@mcp.tool()
def validate_design(path: str) -> dict[str, Any]:
    """Validate a screen design file (CSV or TSV) against the schema.

    Returns every issue with its file line number (header = line 1) and
    severity (error / warning / info), counts of rows missing metadata that
    perturbation-response models need (cell line, timepoint, replicate,
    sequencing run, MOI or dose), the file's schema_version (v1 files are
    upgraded in memory) and field_provenance: for every field, whether its
    values were read from the file, inferred, curated from the paper,
    guessed, missing or not applicable. Guessed key fields are warnings.
    """
    from .validate import validate_design as _validate

    return _validate(path).to_dict()


@mcp.tool()
def compare_screens(paths: list[str], names: list[str] | None = None) -> dict[str, Any]:
    """Compare two or more screens (design CSV/TSV files and/or .h5ad files).

    Reports which variables (cell line, cell type, donor, perturbation type,
    MOI, dose, timepoint, protocol, guide library, control type, guides per
    vector) are shared, differ or are not recorded, with each screen's
    provenance for the value (a note says when a value is a guess), how many
    target genes overlap, per-screen guide-assignment QC (multiplets,
    unassigned) where recorded, and plain-language notes on what that means
    for combining the screens.
    """
    from .compare import compare_screens as _compare

    try:
        return _compare(paths, names=names).to_dict()
    except Exception as exc:
        return _error(exc)


@mcp.tool()
def make_splits(
    path: str,
    holdout_by: Literal["perturbation", "cell_line", "donor"] = "perturbation",
    test_fraction: float = 0.2,
    val_fraction: float = 0.0,
    seed: int = 0,
    output_path: str | None = None,
) -> dict[str, Any]:
    """Make a leakage-safe train/val/test split that holds out whole groups.

    Every row/cell of a perturbation, cell line or donor goes to exactly one
    split. Control guides go to train when holding out perturbations. If
    ``output_path`` is given (.csv/.tsv/.parquet/.json) the per-row
    assignments are written there; the summary lists which groups went where.
    """
    from .splits import make_splits as _make_splits

    try:
        result = _make_splits(
            path, holdout_by=holdout_by, test_fraction=test_fraction, val_fraction=val_fraction, seed=seed
        )
        summary = result.summary()
        if output_path:
            summary["output_path"] = str(result.write(output_path))
        summary["leakage_check"] = "passed"
        return summary
    except Exception as exc:
        return _error(exc)


@mcp.tool()
def export(
    input_path: str,
    output_path: str,
    holdout_by: Literal["perturbation", "cell_line", "donor"] | None = None,
    test_fraction: float = 0.2,
    val_fraction: float = 0.0,
    seed: int = 0,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Export a design file or .h5ad to .h5ad or .parquet with a JSON provenance manifest.

    Optionally adds a leakage-safe ``split`` column. The manifest (written
    next to the output as ``<output>.provenance.json``) records inputs,
    SHA-256 checksums, software versions, every transformation, the schema
    version and per-field provenance (with the guessed fields listed).
    An existing output or manifest is not replaced unless ``overwrite`` is true.
    """
    from .export import export as _export

    try:
        return _export(
            input_path,
            output_path,
            holdout_by=holdout_by,
            test_fraction=test_fraction,
            val_fraction=val_fraction,
            seed=seed,
            overwrite=overwrite,
        ).to_dict()
    except Exception as exc:
        return _error(exc)


@mcp.tool()
def upgrade_design(path: str, output_path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
    """Write a schema-v2 copy of a v1 design file; the input is never modified.

    target_gene becomes a targets list (v1 'A+B' / 'A_B' combination labels
    become 'A;B'), control_type is inferred from control labels and marked
    inferred, and schema_version = 2 is added. A ``<design>.fields.json``
    provenance sidecar is upgraded alongside. Default output:
    ``<stem>.v2<suffix>``; an existing output is not replaced unless ``overwrite`` is true.
    """
    from .schema import upgrade_design as _upgrade

    try:
        return _upgrade(path, output_path, overwrite=overwrite)
    except Exception as exc:
        return _error(exc)


@mcp.tool()
def trace_provenance(path: str) -> dict[str, Any]:
    """Trace an exported .h5ad/.parquet (or its .provenance.json) back to its inputs.

    Re-checks SHA-256 checksums of the file and every reachable input
    (status: verified / changed / not_found), lists each transformation with
    its parameters and software versions, the schema version and per-field
    provenance (which fields were guessed), and follows inputs that were
    themselves exported to give the full lineage.
    """
    from .provenance import trace

    try:
        return trace(path)
    except Exception as exc:
        return _error(exc)


def main(argv: list[str] | None = None) -> None:
    """Run the MCP server on stdio. ``--help`` and ``--version`` print and exit instead."""
    import argparse

    from . import __version__
    from ._name import NAME

    parser = argparse.ArgumentParser(
        prog=f"{NAME}-mcp",
        description=f"Run the {NAME} MCP server over stdio. It takes no other options; an MCP client starts it "
                    "and talks to it on stdin/stdout. The server reads and writes any path the process can reach.",
    )
    parser.add_argument("--version", action="version", version=f"{NAME} {__version__}")
    parser.parse_args(argv)
    mcp.run(transport="stdio")


if __name__ == "__main__":  # pragma: no cover
    main()

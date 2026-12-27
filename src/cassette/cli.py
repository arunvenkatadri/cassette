"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import __version__
from ._name import DISPLAY_NAME, NAME


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, default=str))


def _cmd_schema(args: argparse.Namespace) -> int:
    from .schema import (
        COLUMN_ALIASES,
        PROVENANCE_SUFFIX,
        SCHEMA_VERSION,
        SIDECAR_SUFFIX,
        FieldStatus,
        ScreenDesignRow,
    )

    rows = []
    for name, f in ScreenDesignRow.model_fields.items():
        synonyms = list(COLUMN_ALIASES.get(name, ()))
        if name == "targets":
            synonyms = ["target_gene", *COLUMN_ALIASES["target_gene"], *synonyms]
        rows.append(
            {
                "column": name,
                "required": f.is_required(),
                "synonyms": synonyms,
                "description": f.description or "",
            }
        )
    statuses = [s.value for s in FieldStatus]
    if args.json:
        _print_json({"schema_version": SCHEMA_VERSION, "columns": rows, "provenance_statuses": statuses})
    else:
        print(f"Design schema v{SCHEMA_VERSION}. Add a schema_version column (= {SCHEMA_VERSION}); files without one "
              "are read as v1 and upgraded in memory. Lists are separated with ';'.")
        for r in rows:
            req = "required" if r["required"] else "optional"
            syn = f" (also: {', '.join(r['synonyms'])})" if r["synonyms"] else ""
            print(f"{r['column']:18} {req:8} {r['description']}{syn}")
        print(f"\nProvenance: per row in a <field>{PROVENANCE_SUFFIX} column, or per column in <design>{SIDECAR_SUFFIX} "
              f'({{"fields": {{"timepoint": {{"status": "guessed", "source": "..."}}}}}}). Statuses: {", ".join(statuses)}. '
              "Default: read when the value is in the file, missing when blank.")
    return 0


def _cmd_upgrade(args: argparse.Namespace) -> int:
    from .schema import upgrade_design

    result = upgrade_design(args.design, args.output, overwrite=args.force)
    if args.json:
        _print_json(result)
    else:
        print(f"Upgraded {result['input']} (schema v{result['from_version']}) -> {result['output']} (v{result['to_version']})")
        for change in result["changes"]:
            print(f"  - {change}")
        if result["sidecar"]:
            print(f"Wrote {result['sidecar']}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    from .validate import validate_design

    status = 0
    out = []
    for path in args.design:
        report = validate_design(path)
        out.append(report.to_dict())
        if not args.json:
            print(report.to_text())
        if not report.ok or (args.strict and report.warnings):
            status = 1
    if args.json:
        _print_json(out[0] if len(out) == 1 else out)
    return status


def _cmd_compare(args: argparse.Namespace) -> int:
    from .compare import compare_screens

    report = compare_screens(args.screens, names=args.names)
    if args.json:
        _print_json(report.to_dict())
    else:
        print(report.to_text())
    return 0


def _cmd_split(args: argparse.Namespace) -> int:
    from .splits import make_splits

    result = make_splits(
        args.input,
        holdout_by=args.by,
        test_fraction=args.test,
        val_fraction=args.val,
        seed=args.seed,
        controls=args.controls,
        combos=args.combos,
    )
    if args.output:
        result.write(args.output)
    summary = result.summary()
    if args.json:
        _print_json(summary)
    else:
        print(f"Held out by {args.by} (column '{result.group_column}'), seed {args.seed}")
        for split, groups in result.groups.items():
            if split == "controls":
                where = "train" if args.controls == "train" else "no split (excluded)"
                print(f"  controls {len(groups):4} labels assigned to {where}: {', '.join(groups)}")
                continue
            shown = ", ".join(groups[:8]) + (" ..." if len(groups) > 8 else "")
            print(f"  {split:8} {len(groups):4} groups, {summary['n_rows'].get(split, 0):6} rows: {shown}")
        print("  leakage check: passed (every group is in exactly one split)")
        if result.n_combinations:
            print(
                f"  combinations: {result.n_combinations} multi-gene labels, split by {result.combos}; "
                f"{result.combos_sharing_train_genes} held-out combinations share a gene with train"
            )
        for w in result.warnings:
            print(f"  WARNING  {w}")
        if args.output:
            print(f"Wrote {args.output}")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    from .export import export

    result = export(
        args.input,
        args.output,
        holdout_by=args.split_by,
        test_fraction=args.test,
        val_fraction=args.val,
        seed=args.seed,
        controls=args.controls,
        overwrite=args.force,
    )
    if args.json:
        _print_json(result.to_dict())
    else:
        print(f"Wrote {result.output}")
        print(f"Wrote {result.manifest_path}")
    return 0


def _cmd_trace(args: argparse.Namespace) -> int:
    from .provenance import trace, trace_to_text

    lineage = trace(args.path)
    if args.json:
        _print_json(lineage)
    else:
        print(trace_to_text(lineage))

    def _bad(node: dict) -> bool:
        return node["output_status"] != "verified" or any(
            i["status"] == "changed" or (i["upstream"] and _bad(i["upstream"])) for i in node["inputs"]
        )

    return 1 if _bad(lineage) else 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import main as mcp_main

    mcp_main([])
    return 0


def _add_split_options(p: argparse.ArgumentParser, flag: str, required: bool) -> None:
    p.add_argument(flag, dest="split_by" if flag == "--split-by" else "by", required=required,
                   choices=["perturbation", "cell_line", "donor"], help="what to hold out as whole groups")
    p.add_argument("--test", type=float, default=0.2, help="fraction of groups in test (default 0.2)")
    p.add_argument("--val", type=float, default=0.0, help="fraction of groups in validation (default 0)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--controls", choices=["train", "exclude"], default="train",
                   help="where control rows go when holding out perturbations")
    if flag == "--by":
        p.add_argument("--combos", choices=["components", "label"], default="components",
                       help="multi-gene targets: hold out by gene (default; no held-out gene is seen in train) "
                            "or by whole label (unseen combinations of seen genes)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=NAME, description=f"{DISPLAY_NAME}: curate perturbation-screen data."
    )
    parser.add_argument("--version", action="version", version=f"{NAME} {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("schema", help="show the design-file columns")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_schema)

    p = sub.add_parser("upgrade", help="write a schema-v2 copy of a v1 design file")
    p.add_argument("design", help="CSV/TSV design file")
    p.add_argument("-o", "--output", help="output path (default: <stem>.v2<suffix>)")
    p.add_argument("--force", action="store_true", help="replace the output (and sidecar) if they already exist")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_upgrade)

    p = sub.add_parser("validate", help="validate design file(s) line by line")
    p.add_argument("design", nargs="+", help="CSV/TSV design file(s)")
    p.add_argument("--strict", action="store_true", help="exit non-zero on warnings too")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_validate)

    p = sub.add_parser("compare", help="explain what is shared and what differs between screens")
    p.add_argument("screens", nargs="+", help="two or more design files or .h5ad files")
    p.add_argument("--names", nargs="+", help="display names, one per screen")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_compare)

    p = sub.add_parser("split", help="make leakage-safe train/test splits")
    p.add_argument("input", help="design file or .h5ad")
    _add_split_options(p, "--by", required=True)
    p.add_argument("-o", "--output", help="write assignments (.csv, .tsv, .parquet, .json)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_split)

    p = sub.add_parser("export", help="write .h5ad/.parquet with a provenance manifest")
    p.add_argument("input", help="design file or .h5ad")
    p.add_argument("output", help="output path ending in .h5ad or .parquet")
    p.add_argument("--force", action="store_true", help="replace the output and its manifest if they already exist")
    _add_split_options(p, "--split-by", required=False)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_export)

    p = sub.add_parser("trace", help="trace an exported file back to its inputs via its provenance manifest")
    p.add_argument("path", help="exported .h5ad/.parquet or its .provenance.json")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_trace)

    from .propose.cli import add_subparser as _add_propose

    _add_propose(sub)

    p = sub.add_parser("mcp", help="run the MCP server on stdio")
    p.set_defaults(func=_cmd_mcp)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"{NAME}: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

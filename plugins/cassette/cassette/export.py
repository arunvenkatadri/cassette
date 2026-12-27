"""Export a curated screen with a provenance manifest.

``export`` takes a design file or AnnData file, optionally adds a leakage-safe
split column, writes ``.h5ad`` or ``.parquet`` and writes a JSON manifest next
to it (``<output><MANIFEST_SUFFIX>``) recording inputs, checksums, software
versions, every transformation applied, the design-schema version and the
per-field provenance (read / inferred / curated / guessed / missing).
"""

from __future__ import annotations

import json
import platform
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Literal

import anndata as ad
import pandas as pd

from . import __version__
from ._name import DISTRIBUTION, MANIFEST_SUFFIX, NAME, SLUG
from .io import load_screen, read_anndata, screen_from_anndata, screen_kind
from .schema import SCHEMA_VERSION
from .splits import HoldoutBy, split_frame
from .storage import ArtifactStore, LocalStore, sha256sum
from .validate import validate_design

OUTPUT_FORMATS = {".h5ad": "h5ad", ".parquet": "parquet"}
TRACKED_PACKAGES = (DISTRIBUTION, "anndata", "scanpy", "pandas", "numpy", "pydantic", "pyarrow", "h5py", "mcp")


@dataclass
class ExportResult:
    output: str
    manifest_path: str
    manifest: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"output": self.output, "manifest_path": self.manifest_path, "manifest": self.manifest}


def software_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {"python": platform.python_version()}
    for pkg in TRACKED_PACKAGES:
        try:
            versions[pkg] = version(pkg)
        except PackageNotFoundError:
            versions[pkg] = __version__ if pkg == DISTRIBUTION else None
    return versions


def _anndata_safe(frame: pd.DataFrame) -> pd.DataFrame:
    """Make a table writable to h5ad: string-like object columns become categoricals."""
    out = frame.copy()
    out.index = out.index.astype(str)
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = pd.Categorical(out[col].map(lambda v: None if v is None or pd.isna(v) else str(v)))
    return out


def _parquet_safe(frame: pd.DataFrame) -> pd.DataFrame:
    """Object columns holding mixed types (e.g. MOI 0.3 and 'low') become strings, which Parquet can store."""
    out = frame.copy()
    for col in out.columns:
        if out[col].dtype == object:
            kinds = {type(v) for v in out[col] if v is not None and not (isinstance(v, float) and pd.isna(v))}
            if len(kinds) > 1:
                out[col] = out[col].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
    return out


def guessed_fields(field_provenance: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Fields with any guessed value -> their source (may be empty)."""
    return {
        f: p.get("source", "")
        for f, p in field_provenance.items()
        if p.get("status") == "guessed" or p.get("counts", {}).get("guessed")
    }


def export(
    input_path: str | Path,
    output_path: str | Path,
    *,
    holdout_by: HoldoutBy | None = None,
    test_fraction: float = 0.2,
    val_fraction: float = 0.0,
    seed: int = 0,
    controls: Literal["train", "exclude"] = "train",
    combos: Literal["components", "label"] = "components",
    split_column: str = "split",
    store: ArtifactStore | None = None,
    overwrite: bool = False,
) -> ExportResult:
    """Write ``input_path`` to ``output_path`` (.h5ad or .parquet) plus a provenance manifest.

    For AnnData inputs, ``.h5ad`` output keeps the full object (X, layers,
    obsm, ...) and ``.parquet`` output writes the cell metadata (``obs``) only.
    Design inputs are validated first and exported as a typed table (an h5ad
    from a design has ``obs`` only and zero variables).

    An existing output or manifest is not replaced unless ``overwrite`` is true.
    """
    store = store or LocalStore()
    out_key = Path(output_path)
    fmt = OUTPUT_FORMATS.get(out_key.suffix.lower())
    if fmt is None:
        raise ValueError(f"output must end in one of {sorted(OUTPUT_FORMATS)}, got {out_key.name!r}")

    exists = getattr(store, "exists", None)
    if not overwrite and exists is not None:
        taken = [str(p) for p in (out_key, Path(str(out_key) + MANIFEST_SUFFIX)) if exists(p)]
        if taken:
            raise FileExistsError(f"{', '.join(taken)} already exists; choose another output or allow overwriting (--force)")

    src = store.local_path(input_path)
    kind = screen_kind(src)
    transformations: list[dict[str, Any]] = []

    if kind == "design":
        report = validate_design(src)
        transformations.append(
            {
                "step": "validate_design",
                "ok": report.ok,
                "n_rows": report.n_rows,
                "n_warnings": len(report.warnings),
                "missing_model_metadata": report.missing_model_metadata,
                "schema_version": report.schema_version,
            }
        )
        if report.schema_version != SCHEMA_VERSION:
            transformations.append({"step": "upgrade_schema", "from_version": report.schema_version,
                                    "to_version": SCHEMA_VERSION, "where": "in memory; input file unchanged"})
        screen = load_screen(src)
        table = screen.obs.copy()
        transformations.append({"step": "load_design", "rows_index": "row<file line number>"})
        adata = None
    else:
        adata = read_anndata(src)
        # Build the canonical view from the object already in memory: reading the
        # file a second time doubled peak memory on 300k-cell screens.
        screen = screen_from_anndata(adata, src)
        transformations.append(
            {"step": "load_anndata", "n_obs": int(adata.n_obs), "n_vars": int(adata.n_vars)}
        )
        table = adata.obs
    field_provenance = screen.provenance

    if holdout_by is not None:
        result = split_frame(
            screen.obs,
            holdout_by=holdout_by,
            test_fraction=test_fraction,
            val_fraction=val_fraction,
            seed=seed,
            controls=controls,
            source=str(src),
            combos=combos,
        )
        table[split_column] = result.assignments.to_numpy()
        summary = result.summary()
        transformations.append(
            {
                "step": "make_splits",
                "column": split_column,
                "holdout_by": holdout_by,
                "test_fraction": test_fraction,
                "val_fraction": val_fraction,
                "seed": seed,
                "controls": controls,
                "n_groups": summary["n_groups"],
                "n_rows": summary["n_rows"],
                "combos": combos,
                "n_combinations": summary["n_combinations"],
                "warnings": summary["warnings"],
                "leakage_check": "passed",
            }
        )

    with tempfile.TemporaryDirectory(prefix=f"{SLUG}-") as tmp:
        tmp_out = Path(tmp) / out_key.name
        if fmt == "parquet":
            frame = table.copy()
            frame.insert(0, "obs_id" if kind == "anndata" else "row_id", frame.index.astype(str))
            _parquet_safe(frame.reset_index(drop=True)).to_parquet(tmp_out, index=False)
            note = "cell metadata (obs) only" if kind == "anndata" else "typed design table"
        else:
            if adata is None:
                adata = ad.AnnData(obs=_anndata_safe(table))
                note = "design table as obs; no expression matrix"
            else:
                adata.obs = _anndata_safe(table) if split_column in table else adata.obs
                note = "full AnnData"
            uns = dict(adata.uns.get(SLUG, {})) if isinstance(adata.uns.get(SLUG), dict) else {}
            uns.update({"exported_by": f"{NAME} {software_versions()[DISTRIBUTION]}",
                        "manifest": out_key.name + MANIFEST_SUFFIX,
                        "schema_version": SCHEMA_VERSION,
                        # JSON string: h5ad cannot store None values inside nested dicts
                        "field_provenance": json.dumps(field_provenance)})
            adata.uns[SLUG] = uns
            adata.write_h5ad(tmp_out, compression="gzip")  # scPerturb inputs are gzip; uncompressed was ~4x larger
        transformations.append({"step": "write", "format": fmt, "content": note})

        output_meta = {
            "path": str(out_key),
            "format": fmt,
            "sha256": sha256sum(tmp_out),
            "bytes": tmp_out.stat().st_size,
        }
        manifest = {
            "tool": NAME,
            "distribution": DISTRIBUTION,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "command": " ".join(sys.argv) if sys.argv else None,
            "inputs": [
                {
                    "path": str(input_path),
                    "resolved_path": str(src.resolve()),
                    "kind": kind,
                    "sha256": sha256sum(src),
                    "bytes": src.stat().st_size,
                }
            ],
            "outputs": [output_meta],
            "transformations": transformations,
            "schema_version": SCHEMA_VERSION,
            "field_provenance": field_provenance,
            "guessed_fields": guessed_fields(field_provenance),
            "versions": software_versions(),
            "platform": platform.platform(),
        }
        output_meta["uri"] = store.save(tmp_out, out_key)
        tmp_manifest = Path(tmp) / (out_key.name + MANIFEST_SUFFIX)
        tmp_manifest.write_text(json.dumps(manifest, indent=2, default=str) + "\n")
        manifest_uri = store.save(tmp_manifest, Path(str(out_key) + MANIFEST_SUFFIX))

    return ExportResult(output=output_meta["uri"], manifest_path=manifest_uri, manifest=manifest)

"""Reading screens from disk.

AnnData/scanpy own single-cell IO; this module only routes paths to them and
maps whatever column names a dataset uses onto the design schema's names.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import anndata as ad
import pandas as pd

from ._name import SLUG
from .schema import (
    COLUMN_ALIASES,
    FIELDS,
    FieldStatus,
    is_control_target,
    load_design,
    normalise_column_name,
    parse_timepoint_hours,
)

DESIGN_SUFFIXES = {".csv", ".tsv", ".tab", ".txt"}
ANNDATA_SUFFIXES = {".h5ad"}
# Formats scanpy.read understands beyond .h5ad (10x .h5, loom, mtx, ...).
SCANPY_SUFFIXES = {".h5", ".loom", ".mtx", ".zarr"}


@dataclass
class Screen:
    """A screen loaded for comparison/splitting: a table of rows plus where it came from."""

    name: str
    path: Path
    kind: Literal["design", "anndata"]
    obs: pd.DataFrame
    adata: ad.AnnData | None = field(default=None, repr=False)
    # field -> {"status": read|inferred|curated|guessed|missing|not_applicable, "counts": {...}, "source": ...}
    provenance: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    schema_version: int | None = None  # as declared by the file

    @property
    def unit(self) -> str:
        return "cells" if self.kind == "anndata" else "design rows"


def screen_kind(path: str | Path) -> Literal["design", "anndata"]:
    suffix = Path(path).suffix.lower()
    if suffix in DESIGN_SUFFIXES:
        return "design"
    if suffix in ANNDATA_SUFFIXES | SCANPY_SUFFIXES:
        return "anndata"
    raise ValueError(f"{path}: unsupported file type {suffix!r}; expected CSV/TSV design or .h5ad")


def read_anndata(path: str | Path, backed: bool = False) -> ad.AnnData:
    """Read AnnData via anndata (``.h5ad``) or scanpy (other single-cell formats)."""
    path = Path(path)
    if path.suffix.lower() == ".h5ad":
        return ad.read_h5ad(path, backed="r" if backed else None)
    try:
        import scanpy as sc  # imported lazily: scanpy is slow to import
    except ImportError as exc:
        raise ValueError(
            f"{path.name}: reading {path.suffix or 'this format'} needs scanpy, which is not installed here "
            "(the Claude Code plugin bundle reads .h5ad and design files only); convert the file to .h5ad "
            "or install cassette-bio with pip"
        ) from exc

    if path.suffix.lower() == ".h5":
        return sc.read_10x_h5(path)
    return sc.read(path)


def canonical_obs(obs: pd.DataFrame, uns: dict[str, Any] | None = None) -> pd.DataFrame:
    """Return a copy of ``obs`` with schema column names, filled from ``uns`` metadata.

    Dataset-level metadata (e.g. a single cell line or protocol for the whole
    file) is often stored in ``uns`` rather than ``obs``; we look in
    ``uns[SLUG]`` first and then top-level ``uns`` keys.
    """
    out = pd.DataFrame(index=obs.index)
    for col in obs.columns:
        canonical = normalise_column_name(col)
        if canonical in COLUMN_ALIASES and canonical not in out.columns:
            out[canonical] = obs[col].to_numpy()
        elif col not in out.columns:
            out[col] = obs[col].to_numpy()
    uns = uns or {}
    scoped = uns.get(SLUG, {}) if isinstance(uns.get(SLUG), dict) else {}
    for canonical in COLUMN_ALIASES:
        if canonical in out.columns or canonical == "schema_version":
            continue
        for source in (scoped, uns):
            for key in (canonical, *COLUMN_ALIASES[canonical]):
                if key in source and isinstance(source[key], (str, int, float)):
                    out[canonical] = source[key]
                    break
            if canonical in out.columns:
                break
    if "timepoint" in out.columns:
        out["timepoint"] = out["timepoint"].map(_safe_hours)
    inferred: list[str] = []
    if "guide_assignment" not in out.columns and "n_guides_detected" in out.columns:
        n = pd.to_numeric(out["n_guides_detected"], errors="coerce")
        out["guide_assignment"] = n.map(
            lambda v: None if pd.isna(v) else "unassigned" if v == 0 else "single" if v == 1 else "multiplet"
        ).to_numpy()
        inferred.append("guide_assignment")
    out.attrs["inferred_fields"] = inferred
    if "target_gene" in out.columns:
        ptype = out["perturbation_type"].astype(str).str.lower() if "perturbation_type" in out else None
        is_ctrl = out["target_gene"].map(is_control_target)
        if ptype is not None:
            is_ctrl = is_ctrl | (ptype == "control")
        out["is_control"] = is_ctrl.to_numpy()
    return out


def stored_provenance(uns: dict[str, Any] | None) -> dict[str, dict[str, Any]] | None:
    """Field provenance saved in ``uns[SLUG]["field_provenance"]`` (a dict or a JSON string), if any."""
    scoped = (uns or {}).get(SLUG)
    if not isinstance(scoped, dict) or "field_provenance" not in scoped:
        return None
    value = scoped["field_provenance"]
    if isinstance(value, str):
        value = json.loads(value)
    return {str(k): dict(v) for k, v in dict(value).items()}


def anndata_provenance(canonical: pd.DataFrame, uns: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Per-field provenance for an AnnData screen.

    Uses what an earlier export (or the curator) stored in ``uns``; otherwise a
    field found in ``obs`` or ``uns`` is ``read`` and any other field ``missing``.
    """
    stored = stored_provenance(uns)
    if stored is not None:
        return stored
    n = int(canonical.shape[0])
    out: dict[str, dict[str, Any]] = {}
    for name in FIELDS:
        col = "target_gene" if name == "targets" and "targets" not in canonical.columns else name
        if col not in canonical.columns:
            status = FieldStatus.MISSING
        elif name in canonical.attrs.get("inferred_fields", ()):
            status = FieldStatus.INFERRED
        else:
            status = FieldStatus.READ
        out[name] = {"status": status.value, "counts": {status.value: n}}
    return out


def _safe_hours(v: Any) -> Any:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return parse_timepoint_hours(v)
    except ValueError:
        return v


def load_screen(path: str | Path, name: str | None = None, backed: bool = True) -> Screen:
    """Load a design file (validated, typed) or an AnnData file into a :class:`Screen`."""
    path = Path(path)
    kind = screen_kind(path)
    name = name or path.stem
    if kind == "design":
        obs, report = load_design(path)
        obs.index = [f"row{i + 2}" for i in range(len(obs))]  # "row<file line number>"
        return Screen(name=name, path=path, kind=kind, obs=obs, provenance=report.field_provenance,
                      schema_version=report.schema_version)
    adata = read_anndata(path, backed=backed)
    return screen_from_anndata(adata, path, name)


def screen_from_anndata(adata: ad.AnnData, path: Path, name: str | None = None) -> Screen:
    uns = dict(adata.uns)
    obs = canonical_obs(adata.obs, uns)
    scoped = uns.get(SLUG) if isinstance(uns.get(SLUG), dict) else {}
    version = scoped.get("schema_version")
    return Screen(name=name or path.stem, path=path, kind="anndata", obs=obs, adata=adata,
                  provenance=anndata_provenance(obs, uns), schema_version=int(version) if version else None)

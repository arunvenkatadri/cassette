"""Replay on your own screen: a Cassette design file plus the matching ``.h5ad`` of raw counts.

``screen_from_design`` finds the obs column that holds each cell's perturbation, the control label and the batch column
from the design (and its ``<design>.fields.json`` sidecar, where Cassette records which ``obs`` column every design field
was read from), checks that the two files describe the same perturbations, and builds a
:class:`~cassette.propose.singles.SingleScreen`, the table every replay in :mod:`cassette.propose` works on.

Scope: single-gene perturbations. A screen with combinations (several targets per vector) is refused with a message;
build a pair table with ``cassette propose prepare`` for those.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .singles import SingleScreen, build_single_screen

OBS_CANDIDATES = ("perturbation", "gene", "target_gene", "target", "targets", "guide_target", "gene_target")
BATCH_CANDIDATES = ("batch", "gem_group", "gem_well", "gemgroup", "lane", "sample", "library", "channel")


class DesignMismatch(ValueError):
    """The design and the h5ad do not describe the same screen."""


def _read_obs_var(h5ad: Path):
    import anndata as ad
    import h5py

    with h5py.File(h5ad, "r") as f:
        return ad.io.read_elem(f["obs"]), ad.io.read_elem(f["var"]), f["X"].attrs.get("encoding-type", "dense array")


def _sidecar(design: Path) -> dict:
    for cand in (design.with_suffix(".fields.json"), design.parent / (design.stem + ".fields.json")):
        if cand.exists():
            return json.loads(cand.read_text()).get("fields", {})
    return {}


def _obs_col_from_sidecar(fields: dict, key: str) -> str | None:
    src = str(fields.get(key, {}).get("source", ""))
    return src[4:] if src.startswith("obs.") and " " not in src else None


def _check_raw_counts(h5ad: Path, n: int = 500) -> None:
    import h5py

    with h5py.File(h5ad, "r") as f:
        X = f["X"]
        if isinstance(X, h5py.Group):
            vals = np.asarray(X["data"][: 200000])
        else:
            vals = np.asarray(X[:n]).ravel()
    vals = vals[vals != 0]
    if len(vals) and (vals.min() < 0 or np.abs(vals - np.round(vals)).max() > 1e-3):
        raise DesignMismatch(f"{h5ad}: X does not look like raw counts (negative or non-integer values). The replay normalises "
                             "counts itself (CP10K + log1p); give it the raw-count matrix.")


def screen_from_design(h5ad: str | Path, design: str | Path, *, name: str | None = None, perturbation_col: str | None = None,
                       control_label: str | None = None, batch_col: str | None = None, gene_symbol_col: str | None = None,
                       min_cells: int = 20, n_panel: int = 2000, n_embed: int = 20) -> tuple[SingleScreen, dict]:
    """Build a replayable screen from a Cassette design and its h5ad of raw counts.

    Returns ``(screen, resolution)``; ``resolution`` records which columns were used and how many perturbations matched,
    so the choice is visible in the report. Explicit arguments override what is read from the design.
    """
    from ..schema import load_design

    h5ad, design = Path(h5ad), Path(design)
    table, _ = load_design(design)
    if (table.n_targets > 1).any():
        raise DesignMismatch(f"{design}: {int((table.n_targets > 1).sum())} design rows target several genes; replaying combinations "
                             "needs a pair table (`cassette propose prepare`). Single-gene screens only here.")
    fields = _sidecar(design)
    obs, var, _enc = _read_obs_var(h5ad)
    ctrl_labels = set(table.loc[table.is_control, "target_gene"].astype(str))
    labels = set(table.loc[~table.is_control, "target_gene"].astype(str))

    # perturbation column: explicit > sidecar > the candidate that matches the design's labels best
    cands = [perturbation_col] if perturbation_col else [c for c in [_obs_col_from_sidecar(fields, "targets"), *OBS_CANDIDATES] if c and c in obs.columns]
    if not cands:
        raise DesignMismatch(f"no obs column holds the perturbation: looked for {list(OBS_CANDIDATES)} in {list(obs.columns)}; pass perturbation_col")
    overlap = {c: len(labels & set(obs[c].astype(str))) for c in dict.fromkeys(cands)}
    col = max(overlap, key=lambda c: (overlap[c], c == cands[0]))
    values = set(obs[col].astype(str))
    matched = labels & values
    if not labels or len(matched) < 0.5 * len(labels):
        raise DesignMismatch(f"only {len(matched)} of the design's {len(labels)} perturbation labels occur in obs['{col}'] "
                             f"(overlap per candidate column: {overlap}); the design and the h5ad look like different screens")

    # control label: explicit > the design's control labels that occur in obs
    if control_label is None:
        found = sorted(ctrl_labels & values)
        if not found:
            raise DesignMismatch(f"none of the design's control labels {sorted(ctrl_labels)} occur in obs['{col}']; pass control_label")
        control_label = found[0]
    elif control_label not in values:
        raise DesignMismatch(f"control label {control_label!r} does not occur in obs['{col}']")
    n_ctrl = int((obs[col].astype(str) == control_label).sum())
    if n_ctrl < 100:
        raise DesignMismatch(f"only {n_ctrl} control cells ({control_label!r}); the replay needs a control population to define effects")

    # batch column: explicit > sidecar (gem_well) > common names > none
    if batch_col is None:
        for c in [_obs_col_from_sidecar(fields, "gem_well"), *BATCH_CANDIDATES]:
            if c and c in obs.columns and obs[c].nunique() > 1:
                batch_col = c
                break

    _check_raw_counts(h5ad)
    screen = build_single_screen(h5ad, name=name or design.stem, perturbation_col=col, control_label=control_label, batch_col=batch_col,
                                 n_panel=n_panel, min_cells=min_cells, n_embed=n_embed, gene_symbol_col=gene_symbol_col)
    in_design = len(set(screen.perts) & labels)
    resolution = {"perturbation_col": col, "control_label": control_label, "batch_col": batch_col, "gene_symbol_col": gene_symbol_col,
                  "n_design_perturbations": len(labels), "n_in_h5ad": len(matched), "n_replayable": screen.n_perts,
                  "n_replayable_in_design": in_design, "n_control_cells": n_ctrl,
                  "dropped_for_min_cells": screen.notes.get("n_dropped_low_cells"), "min_cells": min_cells,
                  "design_labels_not_in_h5ad": sorted(labels - values)[:20],
                  "h5ad_labels_not_in_design": sorted(values - labels - {control_label})[:20],
                  "targets_not_in_matrix": screen.notes.get("targets_not_in_matrix")}
    if screen.n_perts < 100:
        resolution["warning"] = (f"only {screen.n_perts} replayable perturbations: the replay has little to choose from; intervals "
                                 "will be wide and the default protocol (50 seeds, batch 50) must be scaled down")
    return screen, resolution

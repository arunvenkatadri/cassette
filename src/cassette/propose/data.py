"""Pseudobulk profiles of single and paired perturbations, built from an .h5ad screen.

Everything the proposer is allowed to see at the start (control, single-gene profiles, the gene panel) is
computed here from control and single-gene cells only. Pair profiles are computed separately and held in
the hidden ``truth`` part of the screen; the campaign loop reveals them one batch at a time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

PAIR_SEP = "_"


@dataclass
class PairScreen:
    """Delta profiles (perturbed minus control pseudobulk) for singles and pairs.

    ``singles`` is what the proposer may always see. ``pairs`` is the hidden truth: it must only reach a
    strategy through ``Campaign.reveal``.
    """

    name: str
    panel: list[str]                      # gene panel (columns of every profile)
    single_genes: list[str]
    singles: np.ndarray                   # (n_singles, n_panel) delta profiles
    single_cells: np.ndarray              # (n_singles,) cell counts
    pair_genes: list[tuple[str, str]]     # (gene_a, gene_b), sorted within the pair
    pairs: np.ndarray                     # (n_pairs, n_panel) delta profiles (HIDDEN TRUTH)
    pair_cells: np.ndarray                # (n_pairs,)
    control_cells: int = 0
    notes: dict = field(default_factory=dict)

    @property
    def n_pairs(self) -> int:
        return len(self.pair_genes)

    def pair_names(self) -> list[str]:
        return [f"{a}{PAIR_SEP}{b}" for a, b in self.pair_genes]

    def single_index(self) -> dict[str, int]:
        return {g: i for i, g in enumerate(self.single_genes)}

    # ---- persistence (npz + json notes) ----------------------------------------------------------
    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            name=self.name,
            panel=np.array(self.panel),
            single_genes=np.array(self.single_genes),
            singles=self.singles,
            single_cells=self.single_cells,
            pair_a=np.array([a for a, _ in self.pair_genes]),
            pair_b=np.array([b for _, b in self.pair_genes]),
            pairs=self.pairs,
            pair_cells=self.pair_cells,
            control_cells=self.control_cells,
            notes=json.dumps(self.notes),
        )

    @classmethod
    def load(cls, path: str | Path) -> "PairScreen":
        z = np.load(path, allow_pickle=False)
        return cls(
            name=str(z["name"]),
            panel=[str(x) for x in z["panel"]],
            single_genes=[str(x) for x in z["single_genes"]],
            singles=z["singles"],
            single_cells=z["single_cells"],
            pair_genes=[(str(a), str(b)) for a, b in zip(z["pair_a"], z["pair_b"])],
            pairs=z["pairs"],
            pair_cells=z["pair_cells"],
            control_cells=int(z["control_cells"]),
            notes=json.loads(str(z["notes"])),
        )


def screen_from_adata(
    adata,
    *,
    name: str = "screen",
    perturbation_col: str = "perturbation",
    control_label: str = "control",
    n_panel: int = 2000,
    min_cells: int = 20,
    filter_cols: dict[str, object] | None = None,
) -> PairScreen:
    """Build a :class:`PairScreen` from an AnnData of raw counts.

    * Cells are normalised to 10,000 counts and log1p-transformed per cell.
    * The gene panel is the ``n_panel`` most variable genes, chosen using **control and single-gene cells
      only**, so pair cells never influence which genes the proposer sees.
    * A perturbation label ``A_B`` is a pair; a label without ``_`` is a single. Labels are sorted.
    * Perturbations with fewer than ``min_cells`` cells are dropped.
    """
    import scanpy as sc
    import scipy.sparse as sp

    obs = adata.obs
    keep = np.ones(adata.n_obs, dtype=bool)
    for col, val in (filter_cols or {}).items():
        keep &= (obs[col] == val).to_numpy()
    labels = obs[perturbation_col].astype(str).to_numpy()
    counts = {lab: int(((labels == lab) & keep).sum()) for lab in np.unique(labels)}

    def parse(lab: str) -> tuple[str, ...]:
        return tuple(sorted(lab.split(PAIR_SEP)))

    singles_lab = [l for l, n in counts.items() if l != control_label and PAIR_SEP not in l and n >= min_cells]
    pairs_lab = [l for l, n in counts.items() if l != control_label and PAIR_SEP in l and n >= min_cells]
    # singles must exist for both members of a pair, otherwise the pair has no additive expectation
    single_set = set(singles_lab)
    pairs_lab = [l for l in pairs_lab if all(g in single_set for g in parse(l))]
    singles_lab.sort()
    pairs_lab.sort(key=lambda l: parse(l))

    X = adata.X
    if not sp.issparse(X):
        X = sp.csr_matrix(X)
    X = X.tocsr().astype(np.float32)
    lib = np.asarray(X.sum(axis=1)).ravel()
    lib[lib == 0] = 1.0
    X = sp.diags(1e4 / lib) @ X
    X.data = np.log1p(X.data)
    X = X.tocsr()

    # --- gene panel from control + singles only
    sel = keep & (np.isin(labels, singles_lab) | (labels == control_label))
    import anndata as ad

    sub = ad.AnnData(X[sel])
    sc.pp.highly_variable_genes(sub, n_top_genes=n_panel, flavor="seurat")
    panel_idx = np.flatnonzero(sub.var["highly_variable"].to_numpy())
    panel = [str(adata.var_names[i]) for i in panel_idx]
    Xp = X[:, panel_idx].tocsr()

    def mean_profile(lab: str) -> tuple[np.ndarray, int]:
        m = (labels == lab) & keep
        return np.asarray(Xp[m].mean(axis=0)).ravel(), int(m.sum())

    ctrl, n_ctrl = mean_profile(control_label)
    singles, s_cells = zip(*(mean_profile(l) for l in singles_lab))
    pairs, p_cells = zip(*(mean_profile(l) for l in pairs_lab))
    return PairScreen(
        name=name,
        panel=panel,
        single_genes=singles_lab,
        singles=np.vstack(singles) - ctrl,
        single_cells=np.array(s_cells),
        pair_genes=[parse(l) for l in pairs_lab],  # type: ignore[misc]
        pairs=np.vstack(pairs) - ctrl,
        pair_cells=np.array(p_cells),
        control_cells=n_ctrl,
        notes={
            "preprocessing": "per-cell CP10K + log1p; pseudobulk mean minus control mean",
            "panel": f"{n_panel} highly variable genes (seurat), chosen on control + single-gene cells only",
            "min_cells": min_cells,
            "filter": {k: str(v) for k, v in (filter_cols or {}).items()},
            "dropped_pairs_without_singles": int(
                sum(1 for l, n in counts.items() if PAIR_SEP in l and n >= min_cells) - len(pairs_lab)
            ),
        },
    )


def load_norman(path: str | Path = "data/raw/NormanWeissman2019_filtered.h5ad", cache: str | Path | None = "data/propose/norman2019.npz") -> PairScreen:
    """Norman 2019 pair screen (K562 CRISPRa). Cached as a small npz so reruns skip the 700 MB read."""
    if cache and Path(cache).exists():
        return PairScreen.load(cache)
    import anndata as ad

    adata = ad.read_h5ad(path)
    screen = screen_from_adata(
        adata,
        name="norman2019",
        filter_cols={"good_coverage": True},
    )
    if cache:
        screen.save(cache)
    return screen

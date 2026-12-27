"""Pseudobulk profiles of single-gene perturbations (Replogle 2022 K562 essential) and control-cell features.

What is built here and who may see it
-------------------------------------
* ``deltas`` / ``panel_idx`` / ``n_cells`` / ``knockdown`` are the **hidden truth** of a campaign. A strategy
  only receives them for perturbations that have been revealed.
* ``ctrl_*`` and ``ctrl_embedding`` come from unperturbed control cells only and are public from round zero.

Conventions shared with the Norman benchmark: per-cell CP10K + log1p, pseudobulk mean minus control mean,
highly-variable-gene panel (Seurat flavour) chosen on control cells only, L2 norm as effect magnitude.
Differences, both forced by the data: the control mean is *batch matched* (48 gem groups; each cell is compared
with the control mean of its own gem group), and the perturbed gene's own entry is set to zero in its profile so
that "effect" means downstream transcriptional change, not the knockdown itself (knockdown is stored separately).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class SingleScreen:
    name: str
    genes_all: list[str]                  # every gene in the matrix (columns of ``deltas``)
    panel_idx: np.ndarray                 # indices into genes_all: the profile panel (HVGs from control cells)
    perts: list[str]                      # perturbed genes (rows)
    deltas: np.ndarray                    # (n_perts, n_genes_all) float32, HIDDEN TRUTH; own target entry zeroed
    n_cells: np.ndarray                   # (n_perts,) HIDDEN until revealed; diagnostics only
    knockdown: np.ndarray                 # (n_perts,) log1p-CP10K drop of the target in perturbed cells; NaN if absent
    target_idx: np.ndarray                # (n_perts,) index of the target in genes_all, -1 if not in the matrix
    ctrl_mean: np.ndarray                 # (n_genes_all,) control mean log-expression       (public)
    ctrl_sd: np.ndarray                   # (n_genes_all,) control sd                        (public)
    ctrl_det: np.ndarray                  # (n_genes_all,) fraction of control cells expressing the gene (public)
    ctrl_embedding: np.ndarray            # (n_genes_all, k) co-expression embedding from controls (public)
    n_ctrl: int = 0
    notes: dict = field(default_factory=dict)

    @property
    def n_perts(self) -> int:
        return len(self.perts)

    def profiles(self) -> np.ndarray:
        return self.deltas[:, self.panel_idx]

    def magnitude(self) -> np.ndarray:
        return np.linalg.norm(self.profiles(), axis=1)

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, name=self.name, genes_all=np.array(self.genes_all), panel_idx=self.panel_idx,
                            perts=np.array(self.perts), deltas=self.deltas, n_cells=self.n_cells,
                            knockdown=self.knockdown, target_idx=self.target_idx, ctrl_mean=self.ctrl_mean,
                            ctrl_sd=self.ctrl_sd, ctrl_det=self.ctrl_det, ctrl_embedding=self.ctrl_embedding,
                            n_ctrl=self.n_ctrl, notes=json.dumps(self.notes))

    @classmethod
    def load(cls, path: str | Path) -> "SingleScreen":
        z = np.load(path, allow_pickle=False)
        return cls(str(z["name"]), [str(x) for x in z["genes_all"]], z["panel_idx"], [str(x) for x in z["perts"]],
                   z["deltas"], z["n_cells"], z["knockdown"], z["target_idx"], z["ctrl_mean"], z["ctrl_sd"],
                   z["ctrl_det"], z["ctrl_embedding"], int(z["n_ctrl"]), json.loads(str(z["notes"])))


def _row_chunk(X, start: int, stop: int, sparse_rows) -> np.ndarray:
    """Rows ``start:stop`` of an h5py ``X`` (dense dataset, or CSR group read through anndata) as a dense float32 array."""
    if sparse_rows is None:
        return np.asarray(X[start:stop], dtype=np.float32)
    return np.asarray(sparse_rows[start:stop].toarray(), dtype=np.float32)


def build_single_screen(h5ad: str | Path, *, name: str = "replogle2022_k562_essential", perturbation_col: str = "perturbation",
                        control_label: str = "control", batch_col: str | None = "batch", n_panel: int = 2000,
                        min_cells: int = 20, n_embed: int = 20, chunk: int = 20000, gene_symbol_col: str | None = None) -> SingleScreen:
    """Stream a raw-count .h5ad in chunks (the Replogle matrix is ~10 GB dense) and build a :class:`SingleScreen`.

    ``X`` may be a dense dataset or a CSR matrix. ``batch_col=None`` treats the screen as one batch (no batch-matched controls).
    ``gene_symbol_col`` names a ``var`` column holding gene symbols when ``var_names`` are something else (for example
    Ensembl IDs); perturbation labels are matched against it to find each target in the matrix."""
    import anndata as ad
    import h5py
    import scanpy as sc
    import scipy.sparse as sp
    from sklearn.utils.extmath import randomized_svd

    with h5py.File(h5ad, "r") as f:
        obs = ad.io.read_elem(f["obs"])
        var = ad.io.read_elem(f["var"])
        X = f["X"]
        sparse_rows = None
        if isinstance(X, h5py.Group):
            enc = X.attrs.get("encoding-type", X.attrs.get("h5sparse_format", ""))
            if str(enc) not in ("csr_matrix", "csr"):
                raise ValueError(f"{h5ad}: X is stored as {enc!r}; only dense or CSR raw counts are supported (convert with anndata)")
            sparse_rows = ad.io.sparse_dataset(X)
            n_obs, n_genes = sparse_rows.shape
        else:
            n_obs, n_genes = X.shape
        labels = obs[perturbation_col].astype(str).to_numpy()
        batches = obs[batch_col].astype(str).to_numpy() if batch_col else np.zeros(n_obs, dtype=str)
        uniq, pcode = np.unique(labels, return_inverse=True)
        ubatch, bcode = np.unique(batches, return_inverse=True)
        n_groups, n_batches = len(uniq), len(ubatch)
        ctrl_code = int(np.flatnonzero(uniq == control_label)[0])
        sums = np.zeros((n_groups, n_genes), dtype=np.float64)
        ctrl_batch_sums = np.zeros((n_batches, n_genes))
        ctrl_sq = np.zeros(n_genes)
        ctrl_det = np.zeros(n_genes)
        ctrl_rows = []
        for start in range(0, n_obs, chunk):
            stop = min(start + chunk, n_obs)
            x = _row_chunk(X, start, stop, sparse_rows)
            lib = x.sum(axis=1, keepdims=True)
            lib[lib == 0] = 1.0
            x = np.log1p(x * (1e4 / lib))
            rows = np.arange(stop - start)
            ind = sp.csr_matrix((np.ones(len(rows)), (pcode[start:stop], rows)), shape=(n_groups, len(rows)))
            sums += ind @ x
            is_c = pcode[start:stop] == ctrl_code
            if is_c.any():
                xc = x[is_c]
                ctrl_rows.append(xc)
                ctrl_sq += (xc.astype(np.float64) ** 2).sum(0)
                ctrl_det += (xc > 0).sum(0)
                indb = sp.csr_matrix((np.ones(is_c.sum()), (bcode[start:stop][is_c], np.arange(is_c.sum()))),
                                     shape=(n_batches, is_c.sum()))
                ctrl_batch_sums += indb @ xc
    Xc = np.vstack(ctrl_rows)
    n_ctrl = Xc.shape[0]
    ctrl_mean = Xc.mean(0)
    ctrl_sd = Xc.std(0)
    ctrl_det = ctrl_det / n_ctrl
    # --- panel: HVGs from control cells only
    sub = ad.AnnData(Xc.copy())
    sc.pp.highly_variable_genes(sub, n_top_genes=n_panel, flavor="seurat")
    panel_idx = np.flatnonzero(sub.var["highly_variable"].to_numpy())
    # --- co-expression embedding from control cells only
    z = (Xc - ctrl_mean) / np.where(ctrl_sd > 0, ctrl_sd, 1.0)
    z = np.clip(z, -10, 10).astype(np.float32)
    u, s, vt = randomized_svd(z, n_components=n_embed, random_state=0, n_iter=4)
    embedding = (vt.T * s / np.sqrt(n_ctrl - 1)).astype(np.float32)
    # --- batch-matched control mean per perturbation
    ctrl_batch_n = np.bincount(bcode[pcode == ctrl_code], minlength=n_batches).astype(float)
    ctrl_batch_mean = ctrl_batch_sums / np.maximum(ctrl_batch_n, 1)[:, None]
    symbols = var[gene_symbol_col].astype(str) if gene_symbol_col else var.index.astype(str)
    gene_index = {}
    for i, g in enumerate(symbols):
        gene_index.setdefault(g, i)
    counts = np.bincount(pcode, minlength=n_groups)
    keep = [i for i, lab in enumerate(uniq) if lab != control_label and counts[i] >= min_cells]
    pert_batch_n = np.zeros((n_groups, n_batches))
    np.add.at(pert_batch_n, (pcode, bcode), 1)
    perts, deltas, ncells, kd, tidx = [], [], [], [], []
    for i in keep:
        w = pert_batch_n[i] / counts[i]
        d = (sums[i] / counts[i] - w @ ctrl_batch_mean).astype(np.float32)
        t = gene_index.get(uniq[i], -1)
        kd.append(-float(d[t]) if t >= 0 else np.nan)
        if t >= 0:
            d[t] = 0.0
        perts.append(str(uniq[i])); deltas.append(d); ncells.append(counts[i]); tidx.append(t)
    return SingleScreen(
        name=name, genes_all=[str(g) for g in symbols], panel_idx=panel_idx, perts=perts, deltas=np.vstack(deltas),
        n_cells=np.array(ncells), knockdown=np.array(kd), target_idx=np.array(tidx), ctrl_mean=ctrl_mean.astype(np.float32),
        ctrl_sd=ctrl_sd.astype(np.float32), ctrl_det=ctrl_det.astype(np.float32), ctrl_embedding=embedding, n_ctrl=n_ctrl,
        notes={"preprocessing": "per-cell CP10K + log1p; pseudobulk mean minus batch-matched control mean; own target entry zeroed",
               "panel": f"{n_panel} highly variable genes (seurat) chosen on control cells only",
               "embedding": f"{n_embed}-d SVD of z-scored control cells (gene loadings x singular values)",
               "min_cells": min_cells, "n_batches": int(n_batches), "n_dropped_low_cells": int((counts[[i for i in range(n_groups) if uniq[i] != control_label]] < min_cells).sum()),
               "targets_not_in_matrix": int(sum(1 for t in tidx if t < 0))})


def load_replogle(path: str | Path = "data/raw/ReplogleWeissman2022_K562_essential.h5ad",
                  cache: str | Path | None = "data/propose/replogle2022_k562_essential.npz") -> SingleScreen:
    if cache and Path(cache).exists():
        return SingleScreen.load(cache)
    screen = build_single_screen(path)
    if cache:
        screen.save(cache)
    return screen


def make_synthetic_single_screen(n_perts: int = 120, n_genes: int = 150, n_panel: int = 60, seed: int = 0) -> SingleScreen:
    """Small synthetic screen with a low-rank effect structure (for tests): co-expressed genes share effects."""
    rng = np.random.default_rng(seed)
    k = 6
    latent = rng.normal(size=(n_genes, k))
    strength = np.exp(rng.normal(0, 0.8, n_genes)) * (rng.random(n_genes) < 0.5 + 0.3)  # some genes matter more
    loadings = rng.normal(size=(k, n_genes))
    genes = [f"g{i}" for i in range(n_genes)]
    t_idx = rng.choice(n_genes, n_perts, replace=False)
    ncells = rng.integers(30, 300, n_perts)
    deltas = (latent[t_idx] * strength[t_idx, None]) @ loadings + rng.normal(size=(n_perts, n_genes)) / np.sqrt(ncells)[:, None]
    deltas[np.arange(n_perts), t_idx] = 0
    emb = (latent / np.linalg.norm(latent, axis=1, keepdims=True) * 3).astype(np.float32)
    mean = (strength * 2 + rng.random(n_genes)).astype(np.float32)
    return SingleScreen("synthetic_singles", genes, np.sort(rng.choice(n_genes, n_panel, replace=False)),
                        [genes[i] for i in t_idx], deltas.astype(np.float32), ncells, rng.random(n_perts), t_idx,
                        mean, np.ones(n_genes, np.float32), np.clip(mean / 4, 0, 1), emb, 500, {"synthetic": True})

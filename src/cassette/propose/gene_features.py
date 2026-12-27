"""Gene-level features for the single-perturbation benchmark.

Only two sources are allowed: control cells (``PublicData``) and the profiles revealed so far.
A candidate gene's features never involve its own (unrevealed) perturbation profile.

control features   : target in the matrix, baseline mean / detection / sd in control cells, 20-d co-expression embedding
response features  : how strongly the *target gene's own expression* moved across the revealed perturbations
                     (rms, mean, share of |z|>2) and its loadings on the top components of the revealed response matrix
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

N_RESP = 8


@dataclass(frozen=True)
class PublicData:
    """Everything known before any perturbation is measured (control cells only)."""

    genes_all: tuple[str, ...]
    panel_idx: np.ndarray
    ctrl_mean: np.ndarray
    ctrl_sd: np.ndarray
    ctrl_det: np.ndarray
    ctrl_embedding: np.ndarray
    n_ctrl: int
    floor_var_sum: float          # sum over panel genes of control variance (pseudobulk noise-floor numerator)


def public_from_screen(screen) -> PublicData:
    sd = screen.ctrl_sd.astype(np.float64)
    return PublicData(tuple(screen.genes_all), screen.panel_idx.copy(), screen.ctrl_mean.copy(), screen.ctrl_sd.copy(),
                      screen.ctrl_det.copy(), screen.ctrl_embedding.copy(), int(screen.n_ctrl),
                      float((sd[screen.panel_idx] ** 2).sum()))


def noise_floor(pub: PublicData, n_cells: np.ndarray) -> np.ndarray:
    """Expected squared norm of pseudobulk noise for a perturbation measured in ``n_cells`` cells."""
    return pub.floor_var_sum * (1.0 / np.asarray(n_cells, dtype=float) + 1.0 / pub.n_ctrl)


def corrected_magnitude(profiles: np.ndarray, n_cells: np.ndarray, pub: PublicData) -> np.ndarray:
    """sqrt(max(||profile||^2 - noise floor, 0)): effect size with the cell-count-dependent noise removed."""
    sq = (np.asarray(profiles, dtype=np.float64) ** 2).sum(1) - noise_floor(pub, n_cells)
    return np.sqrt(np.maximum(sq, 0.0))


def objective_value(profiles: np.ndarray, n_cells: np.ndarray, pub: PublicData) -> np.ndarray:
    """What the model regresses on: log1p of the noise-corrected magnitude."""
    return np.log1p(corrected_magnitude(profiles, n_cells, pub))


def control_feature_names() -> list[str]:
    return ["in_matrix", "ctrl_mean", "ctrl_det", "ctrl_sd"] + [f"emb{i}" for i in range(20)]


def control_features(pub: PublicData, tidx: np.ndarray) -> np.ndarray:
    tidx = np.asarray(tidx, dtype=int)
    ok = tidx >= 0
    t = np.where(ok, tidx, 0)
    emb = pub.ctrl_embedding[t] * ok[:, None]
    cols = [ok.astype(float), pub.ctrl_mean[t] * ok, pub.ctrl_det[t] * ok, pub.ctrl_sd[t] * ok]
    return np.column_stack(cols + [emb]).astype(np.float64)


def response_feature_names() -> list[str]:
    return ["resp_rms_z", "resp_mean_z", "resp_frac_strong"] + [f"resp_pc{i}" for i in range(N_RESP)]


def response_features(pub: PublicData, revealed_deltas: np.ndarray, tidx: np.ndarray) -> np.ndarray:
    """Features from the revealed response matrix R (n_rev x n_genes), in control-sd units."""
    tidx = np.asarray(tidx, dtype=int)
    ok = tidx >= 0
    t = np.where(ok, tidx, 0)
    n_rev = revealed_deltas.shape[0]
    if n_rev < 3:
        return np.zeros((len(tidx), 3 + N_RESP))
    Z = revealed_deltas.astype(np.float64) / np.maximum(pub.ctrl_sd.astype(np.float64), 0.05)
    Z = np.clip(Z, -20, 20)
    col = Z[:, t]
    rms = np.sqrt((col ** 2).mean(0)) * ok
    mean = col.mean(0) * ok
    strong = (np.abs(col) > 2).mean(0) * ok
    # loadings of each gene on the top components of the revealed response matrix (via the small Gram matrix)
    gram = Z @ Z.T
    w, U = np.linalg.eigh(gram)
    order = np.argsort(-w)[:N_RESP]
    w, U = np.maximum(w[order], 1e-9), U[:, order]
    V = (Z.T @ U) / np.sqrt(w)                       # (n_genes, k) unit-norm right singular vectors
    load = V[t] * np.sqrt(w) / np.sqrt(n_rev) * ok[:, None]
    if load.shape[1] < N_RESP:
        load = np.pad(load, ((0, 0), (0, N_RESP - load.shape[1])))
    return np.column_stack([rms, mean, strong, load])


def gene_features(pub: PublicData, revealed_deltas: np.ndarray, tidx: np.ndarray, *, use_response: bool = True) -> np.ndarray:
    parts = [control_features(pub, tidx)]
    if use_response:
        parts.append(response_features(pub, revealed_deltas, tidx))
    return np.column_stack(parts)

"""Features for a candidate pair, built only from what a :class:`View` exposes.

* from the single-gene profiles: effect sizes, cosine / distance between the two singles, the size of the
  additive expectation, and a low-dimensional gene embedding (PCA of the singles' delta profiles);
* from the pairs revealed so far: for each member gene, a shrunk mean of the objective over the *other*
  revealed pairs containing that gene (leave-one-out for pairs that are themselves revealed, so a row never
  sees its own label).

All pair features are symmetric in (A, B).
"""

from __future__ import annotations

import numpy as np

from .campaign import View

N_EMBED = 6
SHRINK = 2.0   # pseudo-count pulling a gene's partner-mean toward the global revealed mean


def gene_embedding(singles: np.ndarray, k: int = N_EMBED) -> np.ndarray:
    """PCA scores of the single-gene delta profiles (fit on singles only)."""
    k = max(1, min(k, singles.shape[0] - 1))
    centred = singles - singles.mean(axis=0, keepdims=True)
    u, s, _ = np.linalg.svd(centred, full_matrices=False)
    scores = u[:, :k] * s[:k]
    return scores / (scores.std(axis=0, keepdims=True) + 1e-9)


def feature_names(k: int = N_EMBED) -> list[str]:
    return (["norm_sum", "norm_min", "norm_max", "cosine", "additive_norm", "single_dist"]
            + [f"emb_sum{i}" for i in range(k)] + [f"emb_absdiff{i}" for i in range(k)]
            + ["te_min", "te_max", "te_sum", "log_partner_count"])


def build_features(view: View, k: int = N_EMBED) -> np.ndarray:
    """(n_pool, n_features) matrix; row order is ``view.pair_genes``. Revealed rows are leave-one-out."""
    idx = view.single_index()
    D = view.singles
    emb = gene_embedding(D, k)
    norms = np.linalg.norm(D, axis=1)
    ia = np.array([idx[a] for a, _ in view.pair_genes])
    ib = np.array([idx[b] for _, b in view.pair_genes])
    da, db = D[ia], D[ib]
    na, nb = norms[ia], norms[ib]
    cos = (da * db).sum(1) / (na * nb + 1e-12)
    cols = [na + nb, np.minimum(na, nb), np.maximum(na, nb), cos,
            np.linalg.norm(da + db, axis=1), np.linalg.norm(da - db, axis=1)]
    ea, eb = emb[ia], emb[ib]
    feats = np.column_stack(cols + [ea + eb, np.abs(ea - eb)])

    # --- revealed-pair gene statistics
    y = view.revealed_values()
    rev = view.revealed_idx
    gsum: dict[str, float] = {}
    gcnt: dict[str, int] = {}
    for i, yi in zip(rev, y):
        for g in view.pair_genes[i]:
            gsum[g] = gsum.get(g, 0.0) + yi
            gcnt[g] = gcnt.get(g, 0) + 1
    total, n_rev = float(y.sum()), len(y)
    own = dict(zip(rev.tolist(), y.tolist()))
    n_pool = view.n_pool
    te = np.zeros((n_pool, 2))
    cnt = np.zeros((n_pool, 2))
    for i, (a, b) in enumerate(view.pair_genes):
        yi = own.get(i)
        if yi is None:
            prior = total / n_rev if n_rev else 0.0
        else:
            prior = (total - yi) / (n_rev - 1) if n_rev > 1 else 0.0
        for j, g in enumerate((a, b)):
            s, c = gsum.get(g, 0.0), gcnt.get(g, 0)
            if yi is not None:
                s, c = s - yi, c - 1
            te[i, j] = (s + SHRINK * prior) / (c + SHRINK)
            cnt[i, j] = c
    extra = np.column_stack([te.min(1), te.max(1), te.sum(1), np.log1p(cnt.sum(1))])
    return np.column_stack([feats, extra])


FEATURE_SETS = {
    "full": None,
    "scalar": ["norm_sum", "norm_min", "norm_max", "cosine", "additive_norm", "single_dist",
               "te_min", "te_max", "te_sum", "log_partner_count"],
    "singles_only": ["norm_sum", "norm_min", "norm_max", "cosine", "additive_norm", "single_dist"],
    "norm_sum": ["norm_sum", "te_sum"],
}


def select_features(X: np.ndarray, name: str, k: int = N_EMBED) -> np.ndarray:
    cols = FEATURE_SETS[name]
    if cols is None:
        return X
    names = feature_names(k)
    return X[:, [names.index(c) for c in cols]]

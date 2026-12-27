#!/usr/bin/env python3
"""Reproduce the second proposer benchmark: which gene to perturb next, Replogle 2022 K562 essential.

    uv run python scripts/fetch_public_screens.py replogle2022_k562_essential   # ~1.5 GB, git-ignored under data/
    uv run python scripts/run_propose_genes_benchmark.py                        # ~25 min on 12 cores (2 min to build the table)

Writes CSV/JSON and one PNG to results/propose/ (files prefixed genes_ / benchmark_replogle2022). The protocol is
fixed in cassette.propose.gene_benchmark.PROTOCOL_GENES. The Norman benchmark (scripts/run_propose_benchmark.py)
is separate and its results are not touched.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cassette.propose.gene_benchmark import run_benchmark_genes
from cassette.propose.singles import load_replogle

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--h5ad", type=Path, default=ROOT / "data/raw/ReplogleWeissman2022_K562_essential.h5ad")
    p.add_argument("--cache", type=Path, default=ROOT / "data/propose/replogle2022_k562_essential.npz")
    p.add_argument("--out", type=Path, default=ROOT / "results/propose")
    p.add_argument("--seeds", type=int, default=None, help="default: protocol value (30)")
    p.add_argument("--workers", type=int, default=None)
    args = p.parse_args()
    screen = load_replogle(args.h5ad, cache=args.cache)
    print(f"{screen.name}: {screen.n_perts} perturbations, {len(screen.panel_idx)} panel genes, {len(screen.genes_all)} genes")
    res = run_benchmark_genes(screen, args.out, n_seeds=args.seeds, workers=args.workers)
    print(res["agg"][res["agg"].hitdef == "corr_decile"][["strategy", "auc", "auc_lo", "auc_hi", "hits@500"]].to_string(index=False))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

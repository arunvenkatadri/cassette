#!/usr/bin/env python3
"""Reproduce the retrospective experiment-proposer benchmark on Norman 2019 (CRISPRa, K562).

    uv run python scripts/fetch_public_screens.py norman2019      # ~0.7 GB, git-ignored under data/
    uv run python scripts/run_propose_benchmark.py                # ~5 min on a laptop

Writes CSV/JSON and one PNG to results/propose/. The protocol (hit definition, strategies, seeds, batch size)
is fixed in cassette.propose.benchmark.PROTOCOL; read it before changing anything here.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cassette.propose.benchmark import run_benchmark
from cassette.propose.data import load_norman

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--h5ad", type=Path, default=ROOT / "data/raw/NormanWeissman2019_filtered.h5ad")
    p.add_argument("--cache", type=Path, default=ROOT / "data/propose/norman2019.npz")
    p.add_argument("--out", type=Path, default=ROOT / "results/propose")
    p.add_argument("--seeds", type=int, default=None, help="default: protocol value (30)")
    p.add_argument("--workers", type=int, default=None)
    args = p.parse_args()
    screen = load_norman(args.h5ad, cache=args.cache)
    print(f"{screen.name}: {len(screen.single_genes)} single genes, {screen.n_pairs} pairs, {len(screen.panel)} panel genes")
    res = run_benchmark(screen, args.out, n_seeds=args.seeds, workers=args.workers)
    print(res["agg"][["objective", "strategy", "auc", "auc_lo", "auc_hi", "to50", "to80"]].to_string(index=False))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

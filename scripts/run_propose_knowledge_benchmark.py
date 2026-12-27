#!/usr/bin/env python3
"""Reproduce the knowledge benchmark: does public prior knowledge help the gene proposer (Replogle 2022 K562 essential)?

    uv run python scripts/fetch_public_screens.py replogle2022_k562_essential   # ~1.5 GB
    uv run python scripts/fetch_knowledge_sources.py                            # ~1.1 GB, checksummed
    uv run python scripts/build_knowledge_base.py                               # ~2 min -> data/knowledge/kb.npz
    uv run python scripts/run_propose_knowledge_benchmark.py                    # about 1.5-2 h on 12 cores

Needs results/propose/genes_*.csv from run_propose_genes_benchmark.py (committed) for the strategies it compares with;
nothing in those files is modified. Writes know_*.csv, benchmark_knowledge.json/.png to results/propose/.
The protocol is PROTOCOL_KNOWLEDGE in cassette.propose.knowledge_benchmark.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cassette.propose.knowledge import KnowledgeBase
from cassette.propose.knowledge_benchmark import run_benchmark_knowledge
from cassette.propose.singles import load_replogle

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--h5ad", type=Path, default=ROOT / "data/raw/ReplogleWeissman2022_K562_essential.h5ad")
    p.add_argument("--cache", type=Path, default=ROOT / "data/propose/replogle2022_k562_essential.npz")
    p.add_argument("--kb", type=Path, default=ROOT / "data/knowledge/kb.npz")
    p.add_argument("--out", type=Path, default=ROOT / "results/propose")
    p.add_argument("--seeds", type=int, default=None, help="default: protocol value (30)")
    p.add_argument("--workers", type=int, default=None)
    a = p.parse_args()
    screen = load_replogle(a.h5ad, cache=a.cache)
    kb = KnowledgeBase.load(a.kb)
    res = run_benchmark_knowledge(screen, kb, a.out, a.out, n_seeds=a.seeds, workers=a.workers,
                                  traces_cache=ROOT / "data/propose/traces_knowledge.pkl")
    t = res["table"]
    print(t[t.hitdef == "corr_decile"][["strategy", "auc", "auc_lo", "auc_hi", "hits@500", "enrich@500"]].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print("reproducibility of re-run existing strategies:\n", res["repro"].to_string(index=False))
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Negative control for the knowledge benchmark: the same knowledge strategies with knowledge shuffled across genes.

Run after scripts/run_propose_knowledge_benchmark.py (needs results/propose/know_hit_runs.csv). Writes know_controls_*.csv.
This control was added after the main protocol was frozen and is reported as such.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cassette.propose.knowledge import KnowledgeBase
from cassette.propose.knowledge_benchmark import run_controls
from cassette.propose.singles import load_replogle

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / "results/propose")
    p.add_argument("--seeds", type=int, default=None)
    p.add_argument("--workers", type=int, default=None)
    a = p.parse_args()
    screen = load_replogle(ROOT / "data/raw/ReplogleWeissman2022_K562_essential.h5ad", cache=ROOT / "data/propose/replogle2022_k562_essential.npz")
    res = run_controls(screen, KnowledgeBase.load(ROOT / "data/knowledge/kb.npz"), a.out, a.out, n_seeds=a.seeds, workers=a.workers)
    print(res["summary"][res["summary"].hitdef == "corr_decile"].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(res["paired"].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

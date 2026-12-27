#!/usr/bin/env python3
"""Check that replay-from-design reproduces the built-in Replogle screen.

Builds the screen from the Cassette design of Replogle 2022 (made by scripts/convert_scperturb.py) and the h5ad with
``cassette.propose.custom.screen_from_design`` and compares it with the one the published benchmarks use (the control label
and perturbation column are different obs columns here: the design reads `obs.gene` / 'non-targeting', the benchmark `obs.perturbation` / 'control').

    uv run python scripts/check_replogle_from_design.py path/to/replogle2022_k562_essential.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from cassette.propose.custom import screen_from_design
from cassette.propose.singles import load_replogle

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    design = Path(sys.argv[1])
    ref = load_replogle(ROOT / "data/raw/ReplogleWeissman2022_K562_essential.h5ad", cache=ROOT / "data/propose/replogle2022_k562_essential.npz")
    new, res = screen_from_design(ROOT / "data/raw/ReplogleWeissman2022_K562_essential.h5ad", design)
    print(res)
    same_perts = new.perts == ref.perts
    print("same perturbations, same order:", same_perts)
    if same_perts:
        print("max |delta difference|:", float(np.abs(new.deltas - ref.deltas).max()))
        print("same panel:", bool(np.array_equal(new.panel_idx, ref.panel_idx)), "same n_cells:", bool(np.array_equal(new.n_cells, ref.n_cells)))
        print("max |ctrl_mean difference|:", float(np.abs(new.ctrl_mean - ref.ctrl_mean).max()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

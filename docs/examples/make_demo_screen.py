"""Write a small synthetic Perturb-seq screen (a Cassette design plus an h5ad of raw counts) so the replay harness can be tried
without downloading anything.

    python docs/examples/make_demo_screen.py demo            # writes demo/demo.h5ad, demo/demo.design.csv and its .fields.json
    cassette propose replay --design demo/demo.design.csv --h5ad demo/demo.h5ad \
        --proposer docs/examples/custom_proposer.py:RidgeOnControls --seeds 3 --workers 1 -o demo/replay

The data are made up (Poisson counts, one knocked-down gene per perturbation plus ten random responders). They exercise the
machinery; **a result on them says nothing about biology or about any proposer**. Sizes are far below the published benchmarks
(60 perturbations), so the replay prints a "non-standard protocol" note.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd


def make_demo_screen(out_dir: str | Path, *, n_perts: int = 60, n_genes: int = 120, n_control_cells: int = 800, seed: int = 0) -> tuple[Path, Path]:
    """Write ``demo.h5ad`` and ``demo.design.csv`` (+ sidecar) into ``out_dir`` and return their paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    genes = [f"G{i}" for i in range(n_genes)]
    perts = genes[:n_perts]
    base = rng.gamma(2.0, 1.0, n_genes)
    blocks, labels, batches = [], [], []
    for label, n_cells in [("non-targeting", n_control_cells)] + [(g, int(rng.integers(30, 60))) for g in perts]:
        mu = base.copy()
        if label != "non-targeting":
            mu[genes.index(label)] *= 0.2                                           # knockdown of the target
            mu[rng.choice(n_genes, 10, replace=False)] *= rng.uniform(1.0, 3.0)     # a few responders
        blocks.append(rng.poisson(mu, size=(n_cells, n_genes)))
        labels += [label] * n_cells
        batches += list(rng.choice(["b1", "b2", "b3"], n_cells))
    obs = pd.DataFrame({"gene": labels, "batch": batches}, index=[f"c{i}" for i in range(len(labels))])
    h5ad = out / "demo.h5ad"
    ad.AnnData(np.vstack(blocks).astype(np.float32), obs=obs, var=pd.DataFrame(index=genes)).write_h5ad(h5ad)

    ids = ["non-targeting"] + perts
    design = pd.DataFrame({
        "schema_version": 2, "guide_id": [f"{g}_1" for g in ids], "guides": [f"{g}_a;{g}_b" for g in ids], "targets": ids,
        "perturbation_type": "CRISPRi", "control_type": ["non_targeting"] + [""] * (len(ids) - 1), "moi": "low", "timepoint": "7d",
        "cell_line": "K562", "gem_well": "gem1", "protocol": "10x 3p v3 (synthetic)"})
    design_csv = out / "demo.design.csv"
    design.to_csv(design_csv, index=False)
    # which h5ad obs column each field was read from (the replay harness uses this to find the perturbation and batch columns)
    (out / "demo.design.fields.json").write_text(json.dumps({"schema_version": 2, "fields": {
        "targets": {"status": "read", "source": "obs.gene"}, "gem_well": {"status": "read", "source": "obs.batch"}}}, indent=2))
    return h5ad, design_csv


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out_dir", nargs="?", default="demo")
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args(argv)
    h5ad, design = make_demo_screen(a.out_dir, seed=a.seed)
    print(f"wrote {h5ad} and {design}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Shared fixtures: small synthetic design files (tests/data) and AnnData screens built on the fly."""

from __future__ import annotations

from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import scipy.sparse as sp

DATA = Path(__file__).parent / "data"


@pytest.fixture
def data_dir() -> Path:
    return DATA


@pytest.fixture
def good_design() -> Path:
    return DATA / "k562_crispri_design.csv"


@pytest.fixture
def rpe1_design() -> Path:
    return DATA / "rpe1_ko_design.tsv"


@pytest.fixture
def broken_design() -> Path:
    return DATA / "broken_design.tsv"


def make_screen_adata(
    *,
    genes: list[str],
    cell_line: str,
    donors: list[str],
    timepoint: str = "7d",
    moi: float = 0.3,
    cells_per_group: int = 5,
    n_vars: int = 20,
    protocol_in_uns: str | None = "10x 3p v3.1",
    seed: int = 0,
) -> ad.AnnData:
    """A tiny Perturb-seq-like AnnData with scPerturb-style obs column names."""
    rng = np.random.default_rng(seed)
    labels = [*genes, "control"]
    rows = []
    for donor in donors:
        for label in labels:
            for _ in range(cells_per_group):
                rows.append(
                    {
                        "perturbation": label,
                        "perturbation_type": "control" if label == "control" else "CRISPRi",
                        "cell_line": cell_line,
                        "donor": donor,
                        "time": timepoint,
                        "moi": moi,
                    }
                )
    obs = pd.DataFrame(rows)
    obs.index = [f"cell{i}" for i in range(len(obs))]
    X = sp.csr_matrix(rng.poisson(1.0, size=(len(obs), n_vars)).astype(np.float32))
    var = pd.DataFrame(index=[f"G{i}" for i in range(n_vars)])
    adata = ad.AnnData(X=X, obs=obs, var=var)
    if protocol_in_uns:
        adata.uns["protocol"] = protocol_in_uns
    return adata


@pytest.fixture
def h5ad_factory(tmp_path):
    def _make(name: str, **kwargs) -> Path:
        path = tmp_path / f"{name}.h5ad"
        make_screen_adata(**kwargs).write_h5ad(path)
        return path

    return _make


@pytest.fixture
def k562_h5ad(h5ad_factory) -> Path:
    return h5ad_factory("k562", genes=["MYC", "GATA1", "TP53", "KLF1"], cell_line="K562", donors=["D1", "D2", "D3"])


@pytest.fixture
def hepg2_h5ad(h5ad_factory) -> Path:
    return h5ad_factory(
        "hepg2",
        genes=["MYC", "TP53", "HNF4A"],
        cell_line="HepG2",
        donors=["D4"],
        timepoint="48h",
        protocol_in_uns="10x 5p v2",
    )

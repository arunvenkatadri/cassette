import json
from pathlib import Path

import anndata as ad
import pandas as pd
import pytest

from cassette._name import MANIFEST_SUFFIX, SLUG
from cassette.export import export
from cassette.storage import ArtifactStore, LocalStore, sha256sum


def _manifest(path: Path) -> dict:
    return json.loads(Path(str(path) + MANIFEST_SUFFIX).read_text())


def test_design_to_parquet_with_split(good_design, tmp_path):
    out = tmp_path / "design.parquet"
    result = export(good_design, out, holdout_by="perturbation", test_fraction=0.34)
    frame = pd.read_parquet(out)
    assert len(frame) == 28 and "split" in frame and frame["row_id"].iloc[0] == "row2"
    m = _manifest(out)
    assert m == result.manifest
    assert m["tool"] == "cassette"
    assert m["inputs"][0]["sha256"] == sha256sum(good_design)
    assert m["outputs"][0]["sha256"] == sha256sum(out)
    steps = [t["step"] for t in m["transformations"]]
    # the fixture is a v1 file: it is upgraded in memory, and the manifest says so
    assert steps == ["validate_design", "upgrade_schema", "load_design", "make_splits", "write"]
    assert m["transformations"][3]["leakage_check"] == "passed"
    assert m["schema_version"] == 2 and m["field_provenance"]["cell_line"]["status"] == "read"
    for pkg in ("python", "anndata", "scanpy", "pandas", "cassette-bio"):
        assert m["versions"][pkg]


def test_design_to_h5ad(good_design, tmp_path):
    out = tmp_path / "design.h5ad"
    export(good_design, out)
    adata = ad.read_h5ad(out)
    assert adata.n_obs == 28 and adata.n_vars == 0
    assert adata.uns[SLUG]["manifest"] == "design.h5ad" + MANIFEST_SUFFIX
    assert set(adata.obs["cell_line"]) == {"K562"}


def test_h5ad_roundtrip_keeps_matrix(k562_h5ad, tmp_path):
    out = tmp_path / "curated.h5ad"
    export(k562_h5ad, out, holdout_by="donor", test_fraction=0.34)
    src, dst = ad.read_h5ad(k562_h5ad), ad.read_h5ad(out)
    assert dst.shape == src.shape
    assert (dst.X != src.X).nnz == 0
    per_donor = dst.obs.groupby("donor", observed=True)["split"].nunique()
    assert (per_donor == 1).all()
    assert _manifest(out)["transformations"][0]["step"] == "load_anndata"


def test_h5ad_to_parquet_writes_obs(k562_h5ad, tmp_path):
    out = tmp_path / "cells.parquet"
    export(k562_h5ad, out)
    frame = pd.read_parquet(out)
    assert frame["obs_id"].iloc[0] == "cell0" and "perturbation" in frame


def test_invalid_design_refuses_export(broken_design, tmp_path):
    with pytest.raises(ValueError):
        export(broken_design, tmp_path / "x.parquet")
    assert not (tmp_path / "x.parquet").exists()


def test_bad_output_suffix(good_design, tmp_path):
    with pytest.raises(ValueError, match="output must end"):
        export(good_design, tmp_path / "x.csv")


class RecordingStore:
    """A stand-in for e.g. a LaminDB-backed store: proves export only uses the interface."""

    def __init__(self, root: Path):
        self.inner = LocalStore(root)
        self.saved: list[str] = []

    def local_path(self, uri):
        return self.inner.local_path(uri)

    def save(self, local_file, key):
        self.saved.append(str(key))
        return "mem://" + str(key)


def test_custom_store(good_design, tmp_path):
    store = RecordingStore(tmp_path)
    assert isinstance(store, ArtifactStore)
    result = export(good_design, "out/screen.parquet", store=store)
    assert store.saved == ["out/screen.parquet", "out/screen.parquet" + MANIFEST_SUFFIX]
    assert result.output == "mem://out/screen.parquet"


def test_local_store_root(good_design, tmp_path):
    result = export(good_design, "nested/screen.parquet", store=LocalStore(tmp_path))
    assert Path(result.output) == (tmp_path / "nested/screen.parquet").resolve()

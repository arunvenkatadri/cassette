"""Regressions found by running Cassette on public scPerturb screens (scripts/run_real_data_checks.py).

Each test reproduces, at toy scale, the shape of metadata that broke on real data.
"""

from __future__ import annotations

import anndata as ad
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from cassette.compare import compare_screens
from cassette.schema import ScreenDesignRow
from cassette.validate import validate_design


def _write_h5ad(path, obs: dict, uns: dict | None = None):
    obs = pd.DataFrame(obs)
    obs.index = [f"c{i}" for i in range(len(obs))]
    a = ad.AnnData(X=np.zeros((len(obs), 2), dtype=np.float32), obs=obs)
    a.uns.update(uns or {})
    a.write_h5ad(path)
    return path


# --- 1. generic "CRISPR" is not knockout ------------------------------------
# scPerturb labels every CRISPR screen perturbation_type="CRISPR", whether KO,
# CRISPRi or CRISPRa. Cassette used to alias it to crispr_ko.


@pytest.mark.parametrize("label", ["CRISPR", "crispr", "Cas9", "CRISPR-Cas9"])
def test_generic_crispr_label_is_rejected_not_read_as_knockout(label):
    with pytest.raises(ValidationError, match="ambiguous"):
        ScreenDesignRow(guide_id="g1", target_gene="MYC", perturbation_type=label)


@pytest.mark.parametrize("label", ["crispr_ko", "CRISPRko", "knockout", "KO"])
def test_explicit_knockout_labels_still_work(label):
    row = ScreenDesignRow(guide_id="g1", target_gene="MYC", perturbation_type=label)
    assert row.perturbation_type.value == "crispr_ko"


def test_validator_explains_generic_crispr(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("guide_id,target_gene,perturbation_type\ng1,MYC,CRISPR\nnt,non-targeting,control\n")
    report = validate_design(p)
    assert not report.ok
    msg = report.errors[0].message
    assert "ambiguous" in msg and "crispri" in msg


def test_compare_does_not_call_generic_crispr_shared(tmp_path):
    a = _write_h5ad(tmp_path / "a.h5ad", {"perturbation": ["MYC", "control"], "perturbation_type": ["CRISPR", "CRISPR"]})
    b = _write_h5ad(tmp_path / "b.h5ad", {"perturbation": ["MYC", "control"], "perturbation_type": ["CRISPR", "CRISPR"]})
    report = compare_screens([a, b])
    var = next(v for v in report.variables if v.variable == "perturbation_type")
    assert var.status != "shared"
    assert "ambiguous" in var.note.lower()


def test_compare_normalises_modality_aliases(tmp_path):
    a = _write_h5ad(tmp_path / "a.h5ad", {"perturbation": ["MYC"], "perturbation_type": ["CRISPRi"]})
    b = _write_h5ad(tmp_path / "b.h5ad", {"perturbation": ["MYC"], "perturbation_type": ["crispri"]})
    var = next(v for v in compare_screens([a, b]).variables if v.variable == "perturbation_type")
    assert var.status == "shared"


# --- 2. combinatorial perturbations leak through perturbation hold-outs -----
# Norman 2019 labels dual perturbations "SET_KLF1"; KLF1 alone is another label.
# Holding out labels put KLF1 in train and SET_KLF1 in test (or the reverse).

from cassette.schema import target_components  # noqa: E402
from cassette.splits import split_frame  # noqa: E402


@pytest.mark.parametrize(
    "label, parts",
    [("KLF1", ["KLF1"]), ("SET_KLF1", ["SET", "KLF1"]), ("CEBPE+RUNX1T1", ["CEBPE", "RUNX1T1"]),
     ("A;B", ["A", "B"]), ("C19orf26", ["C19orf26"]), ("KLF1_KLF1", ["KLF1"])],
)
def test_target_components(label, parts):
    assert target_components(label) == parts


def _combo_obs():
    singles = [f"G{i}" for i in range(12)]
    combos = [f"G{i}_G{i + 1}" for i in range(0, 11, 2)] + ["G0_G5", "G3_G8"]
    labels = singles + combos + ["control"]
    obs = pd.DataFrame({"target_gene": labels * 3})
    obs["is_control"] = obs["target_gene"] == "control"
    obs.index = [f"c{i}" for i in range(len(obs))]
    return obs


@pytest.mark.parametrize("seed", range(5))
def test_combinations_never_share_a_gene_across_train_and_test(seed):
    obs = _combo_obs()
    res = split_frame(obs, "perturbation", test_fraction=0.3, val_fraction=0.2, seed=seed)
    pairs = {(lab, sp) for lab, sp in zip(obs["target_gene"], res.assignments) if lab != "control"}
    train_genes = {g for lab, sp in pairs if sp == "train" for g in target_components(lab)}
    held_out = [lab for lab, sp in pairs if sp != "train"]
    assert held_out
    for lab in held_out:  # every held-out label has a gene never seen in train
        assert set(target_components(lab)) - train_genes, lab
    for lab in held_out:  # and single-gene held-out labels are fully unseen
        if len(target_components(lab)) == 1:
            assert lab not in train_genes
    assert res.summary()["n_combinations"] == 8


def test_label_split_on_norman_shape_leaks_single_genes():
    """Documents why components is the default: by label, a held-out combo can be fully seen."""
    obs = _combo_obs()
    leaky = 0
    for seed in range(10):
        res = split_frame(obs, "perturbation", test_fraction=0.3, seed=seed, combos="label")
        train = {g for lab, sp in zip(obs["target_gene"], res.assignments) if sp == "train" for g in target_components(lab)}
        leaky += sum(1 for lab, sp in set(zip(obs["target_gene"], res.assignments))
                     if sp == "test" and len(target_components(lab)) > 1 and set(target_components(lab)) <= train)
    assert leaky > 0


def test_combinations_can_be_split_by_label_on_request():
    obs = _combo_obs()
    res = split_frame(obs, "perturbation", test_fraction=0.3, seed=0, combos="label")
    assert len(res.groups["train"]) + len(res.groups["test"]) == 20  # every label is its own group


# --- 3. comparability notes across three or more screens ----------------------


def _design(tmp_path, name, rows, header="guide_id,target_gene,perturbation_type,cell_line"):
    p = tmp_path / f"{name}.csv"
    p.write_text(header + "\n" + "\n".join(rows) + "\n")
    return p


@pytest.fixture
def three_screens(tmp_path):
    rep = _design(tmp_path, "replogle", ["g1,MYC,crispri,K562", "g2,TP53,crispri,K562", "g3,GATA1,crispri,K562",
                                         "nt,non-targeting,control,K562"])
    nor = _design(tmp_path, "norman", ["a,KLF1,crispra,K562", "b,KLF1+SET,crispra,K562", "c,MYC,crispra,K562",
                                       "nt,control,control,K562"])
    tia = _design(tmp_path, "tian", ["x,TP53,crispri,WTC11", "y,MAPT,crispri,WTC11", "nt,control,control,WTC11"])
    return [rep, nor, tia]


def test_notes_group_screens_that_share_a_value(three_screens):
    report = compare_screens(three_screens)
    note = next(v for v in report.variables if v.variable == "cell_line").note
    assert "replogle and norman use K562" in note
    assert "tian uses WTC11" in note


def test_donor_not_reported_for_cell_line_screens(three_screens):
    report = compare_screens(three_screens)
    assert "donor_id" not in [v.variable for v in report.variables]


def test_crispri_vs_crispra_note_mentions_direction(three_screens):
    note = next(v for v in compare_screens(three_screens).variables if v.variable == "perturbation_type").note
    assert "opposite" in note


def test_gene_overlap_counts_genes_not_combination_labels_and_reports_pairs(three_screens):
    report = compare_screens(three_screens)
    ov = report.perturbation_overlap
    assert ov["per_screen"] == {"replogle": 3, "norman": 3, "tian": 2}  # KLF1, SET, MYC
    assert ov["pairwise"]["replogle|norman"]["shared"] == 1  # MYC
    assert ov["pairwise"]["replogle|tian"]["shared"] == 1  # TP53
    text = report.to_text()
    assert "replogle and tian share 1" in text
    assert "norman has 1 multi-gene perturbation" in text


def test_measured_gene_overlap_for_anndata(tmp_path):
    def mk(name, genes):
        obs = pd.DataFrame({"perturbation": ["MYC", "control"]}, index=["c0", "c1"])
        a = ad.AnnData(X=np.zeros((2, len(genes)), dtype=np.float32), obs=obs, var=pd.DataFrame(index=genes))
        p = tmp_path / f"{name}.h5ad"
        a.write_h5ad(p)
        return p

    report = compare_screens([mk("a", ["G1", "G2", "G3", "G4"]), mk("b", ["G3", "G4", "G5"])])
    assert report.measured_genes["shared"] == 2
    assert any("measured genes" in line.lower() and "2 of 5" in line for line in report.summary)


# --- 4. validator output at real-data scale ---------------------------------
# Pooling three converted screens gave ~3,800 identical per-row warnings.


def test_repeated_row_warnings_are_collapsed(tmp_path):
    rows = [f"g{i},G{i},crispri,K562,,RUN1" for i in range(500)]
    p = _design(tmp_path, "big", rows, header="guide_id,target_gene,perturbation_type,cell_line,timepoint,sequencing_run_id")
    report = validate_design(p)
    timepoint_warnings = [w for w in report.warnings if "timepoint" in w.message]
    assert len(timepoint_warnings) == 1
    w = timepoint_warnings[0]
    assert w.line == 2 and "500 rows" in w.message and "lines 2-501" in w.message
    assert report.missing_model_metadata["timepoint"] == 500


def test_few_row_warnings_stay_per_line(tmp_path):
    rows = ["g1,MYC,crispri,K562,,RUN1", "g2,TP53,crispri,K562,7d,RUN1", "g3,GATA1,crispri,K562,,RUN1"]
    p = _design(tmp_path, "small", rows, header="guide_id,target_gene,perturbation_type,cell_line,timepoint,sequencing_run_id")
    lines = [w.line for w in validate_design(p).warnings if "timepoint" in w.message]
    assert lines == [2, 4]


# --- 5. hold-outs that are confounded or lopsided ----------------------------
# Holding out cell line on the pooled screens put 98% of rows in test, and the
# held-out line also differed in protocol (it came from another lab).


def test_split_warns_when_holdout_is_confounded_and_lopsided():
    obs = pd.DataFrame({
        "cell_line": ["K562"] * 98 + ["WTC11"] * 2,
        "protocol": ["10x v3"] * 98 + ["CROP-seq"] * 2,
        "target_gene": ["MYC"] * 100,
    })
    obs.index = [f"r{i}" for i in range(100)]
    res = split_frame(obs, "cell_line", test_fraction=0.34, seed=0)
    warnings = " ".join(res.warnings)
    assert "protocol" in warnings and "confounded" in warnings
    test_share = res.summary()["n_rows"].get("test", 0) / 100
    if test_share > 0.5 or test_share < 0.1:
        assert "rows" in warnings
    assert res.summary()["warnings"] == res.warnings


# --- 6. export at real-data scale -------------------------------------------
# Exporting Tian 2021 (290 MB gzip h5ad) wrote 1.15 GB: compression was dropped.

import h5py  # noqa: E402

from cassette.export import export  # noqa: E402


def test_export_h5ad_is_compressed(k562_h5ad, tmp_path):
    out = tmp_path / "out.h5ad"
    export(k562_h5ad, out, holdout_by="perturbation")
    with h5py.File(out) as f:
        x = f["X"]
        ds = x["data"] if isinstance(x, h5py.Group) else x
        assert ds.compression == "gzip"


def test_export_manifest_records_split_warnings_and_combos(tmp_path):
    obs = pd.DataFrame({"perturbation": ["A", "B", "A_B", "C", "D", "control"] * 2})
    p = _write_h5ad(tmp_path / "combo.h5ad", obs.to_dict("list"))
    res = export(p, tmp_path / "out.parquet", holdout_by="perturbation", test_fraction=0.3)
    step = next(s for s in res.manifest["transformations"] if s["step"] == "make_splits")
    assert step["combos"] == "components"
    assert "warnings" in step

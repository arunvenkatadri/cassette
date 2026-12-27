import pytest

from cassette.compare import compare_screens


def _var(report, name):
    return next(v for v in report.variables if v.variable == name)


def test_design_vs_design(good_design, rpe1_design):
    report = compare_screens([good_design, rpe1_design])
    for name in ("cell_line", "moi", "timepoint", "protocol", "perturbation_type", "pool_id"):
        assert _var(report, name).status == "different", name
    assert "donor_id" not in [v.variable for v in report.variables]  # both are cell-line screens
    assert "dose" not in report.to_dict()["not_recorded"]  # irrelevant for genetic screens
    ov = report.perturbation_overlap
    assert ov["shared_targets"] == 3 and ov["union_targets"] == 8
    text = report.to_text()
    assert "Cell line differs" in text and "K562" in text and "RPE1" in text


def test_identical_screens_share_everything(good_design):
    report = compare_screens([good_design, good_design])
    d = report.to_dict()
    assert {"cell_line", "moi", "timepoint", "protocol"} <= set(d["shared"])
    assert d["differ"] == []
    assert [s["name"] for s in d["screens"]] == ["k562_crispri_design", "k562_crispri_design#2"]


def test_h5ad_screens(k562_h5ad, hepg2_h5ad):
    report = compare_screens([k562_h5ad, hepg2_h5ad])
    assert _var(report, "cell_line").status == "different"
    assert _var(report, "donor_id").status == "different"
    assert _var(report, "moi").status == "shared"
    # protocol comes from adata.uns
    assert _var(report, "protocol").values == {"k562": ["10x 3p v3.1"], "hepg2": ["10x 5p v2"]}
    assert _var(report, "timepoint").status == "different"
    assert report.perturbation_overlap["shared_targets"] == 2  # MYC, TP53
    assert report.screens[0]["unit"] == "cells"


def test_mixed_inputs_and_partial_overlap(good_design, h5ad_factory):
    same_line = h5ad_factory("k562b", genes=["MYC", "SPI1"], cell_line="K562", donors=["D1"], timepoint="7d")
    report = compare_screens([good_design, same_line], names=["design", "cells"])
    assert _var(report, "cell_line").status == "shared"
    assert _var(report, "timepoint").status == "shared"
    assert _var(report, "donor_id").status == "not_recorded"
    assert "not recorded for design" in _var(report, "donor_id").note


def test_needs_two_screens(good_design):
    with pytest.raises(ValueError):
        compare_screens([good_design])

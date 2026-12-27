"""Schema v2: the concepts the v1 schema could not express on real screens (Replogle 2022, Norman 2019,
Tian 2021), schema versioning with a v1 -> v2 upgrade, and per-field provenance carried through
validate, compare, export and the provenance manifest."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from cassette._name import MANIFEST_SUFFIX, SLUG
from cassette.cli import main
from cassette.compare import compare_screens
from cassette.export import export
from cassette.provenance import trace, trace_to_text
from cassette.schema import (
    SCHEMA_VERSION,
    ControlType,
    GuideAssignment,
    MoiLevel,
    ScreenDesignRow,
    load_design,
    load_design_table,
    upgrade_design,
)
from cassette.splits import make_splits
from cassette.validate import validate_design

V2 = "dual_guide_v2_design.csv"


@pytest.fixture
def v2_design(data_dir, tmp_path):
    """The v2 fixture and its provenance sidecar, copied so tests can write next to it."""
    for name in (V2, V2.replace(".csv", ".fields.json")):
        shutil.copy(data_dir / name, tmp_path / name)
    return tmp_path / V2


def _row(**kw):
    return ScreenDesignRow.model_validate({"guide_id": "g1", "targets": "MYC", "perturbation_type": "crispri", **kw})


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return p


def _var(report, name):
    return next(v for v in report.variables if v.variable == name)


# --- 1. dual-guide vectors ---------------------------------------------------


def test_row_carries_a_pair_of_guides():
    row = _row(guides="MYC_a;MYC_b")
    assert row.guides == ["MYC_a", "MYC_b"]
    assert _row(guides="NAF1_+_164087918.23-P1P2|NAF1_-_164087674.23-P1P2").guides[1].startswith("NAF1_-")  # Replogle form
    assert _row(guides=["a", "b", "c"]).guides == ["a", "b", "c"]  # or a longer list
    rec = _row(guides="MYC_a;MYC_b").to_record()
    assert rec["guides"] == "MYC_a;MYC_b" and rec["n_guides"] == 2


def test_guides_per_vector_is_compared(v2_design, good_design):
    report = compare_screens([v2_design, good_design], names=["dual", "single"])
    var = _var(report, "guides_per_vector")
    assert var.values["dual"] == [2] and var.values["single"] is None
    assert var.status == "not_recorded"


# --- 2. combinatorial perturbations ------------------------------------------


def test_targets_is_a_list_and_label_is_derived():
    row = _row(targets="KLF1;SET")
    assert row.targets == ["KLF1", "SET"] and row.is_combination and row.target_gene == "KLF1+SET"
    assert _row(targets=["KLF1", "SET"]).targets == ["KLF1", "SET"]
    # a control slot in a dual vector is not a second target
    assert _row(targets="CELF2;non-targeting").targets == ["CELF2"]


@pytest.mark.parametrize("label", ["SET_KLF1", "SET+KLF1", "SET;KLF1", "SET|KLF1"])
def test_v1_combination_labels_still_read(label):
    row = ScreenDesignRow(guide_id="g", target_gene=label, perturbation_type="crispra")
    assert row.targets == ["SET", "KLF1"]


def test_validator_points_v1_combinations_at_targets(tmp_path):
    p = _write(tmp_path, "d.csv", "guide_id,target_gene,perturbation_type\ng1,SET_KLF1,crispra\nnt,control,control\n")
    report = validate_design(p)
    assert report.ok
    info = [i for i in report.issues if i.column == "target_gene"]
    assert info and "targets" in info[0].message
    df = load_design_table(p)
    assert df.loc[0, "targets"] == "SET;KLF1" and df.loc[0, "n_targets"] == 2


def test_combinations_split_by_component(v2_design):
    res = make_splits(v2_design, "perturbation", test_fraction=0.4, seed=1)
    assert res.n_combinations == 1


# --- 3. targeted element -----------------------------------------------------


def test_target_element_is_separate_from_gene(v2_design):
    df = load_design_table(v2_design)
    gata1 = df[df["target_gene"] == "GATA1"]
    assert set(gata1["target_element"]) == {"P1", "P2"}
    # two elements of one gene are one perturbation group for splits
    res = make_splits(v2_design, "perturbation", test_fraction=0.4, seed=0)
    assert len(set(res.assignments[gata1.index.map(lambda i: f"row{i + 2}")])) == 1


# --- 4. 10x lane / GEM well --------------------------------------------------


def test_gem_well_is_its_own_column(tmp_path):
    p = _write(tmp_path, "d.csv", "guide_id,gene,perturbation_type,gemgroup,seq_run,replicate\ng1,MYC,crispri,3,RUN1,1\n"
               "nt,non-targeting,control,4,RUN1,1\n")
    df = load_design_table(p)
    assert list(df["gem_well"]) == ["3", "4"]
    assert list(df["sequencing_run_id"]) == ["RUN1", "RUN1"] and list(df["replicate"]) == [1, 1]


# --- 5. cell type / differentiation state ------------------------------------


def test_cell_type_differs_within_one_cell_line(v2_design, tmp_path):
    other = tmp_path / "ipsc.csv"
    df = pd.read_csv(v2_design, dtype=str, keep_default_na=False)
    df["cell_type"] = "iPSC"
    df.to_csv(other, index=False)
    report = compare_screens([v2_design, other], names=["neurons", "ipsc"])
    assert _var(report, "cell_line").status == "shared"
    ct = _var(report, "cell_type")
    assert ct.status == "different" and "differentiation state" in ct.note


# --- 6. qualitative MOI ------------------------------------------------------


def test_moi_number_or_level():
    assert _row(moi="0.3").moi == 0.3
    assert _row(moi="low").moi is MoiLevel.LOW and _row(moi="High MOI").moi is MoiLevel.HIGH
    with pytest.raises(ValidationError, match="low"):
        _row(moi="medium")
    with pytest.raises(ValidationError, match="greater than or equal to 0"):
        _row(moi="-1")


def test_qualitative_moi_in_compare_and_parquet(v2_design, good_design, tmp_path):
    report = compare_screens([v2_design, good_design], names=["v2", "v1"])
    moi = _var(report, "moi")
    assert moi.values == {"v2": ["low"], "v1": [0.3]} and "qualitative" in moi.note
    mixed = tmp_path / "mixed.csv"
    mixed.write_text("guide_id,target_gene,perturbation_type,moi\ng1,MYC,crispri,low\ng2,TP53,crispri,0.3\n"
                     "nt,non-targeting,control,0.3\n")
    export(mixed, tmp_path / "mixed.parquet")
    assert list(pd.read_parquet(tmp_path / "mixed.parquet")["moi"]) == ["low", "0.3", "0.3"]


# --- 8. control type ---------------------------------------------------------


def test_control_type_inferred_or_given():
    assert ScreenDesignRow(guide_id="nt", target_gene="non-targeting", perturbation_type="crispri").control_type \
        is ControlType.NON_TARGETING
    assert ScreenDesignRow(guide_id="s", target_gene="intergenic", perturbation_type="crispr_ko").control_type \
        is ControlType.SAFE_TARGETING
    assert ScreenDesignRow(guide_id="c", target_gene="control", perturbation_type="control").control_type is None
    safe = _row(targets="AAVS1", control_type="safe-targeting")
    assert safe.is_control and safe.control_type is ControlType.SAFE_TARGETING
    with pytest.raises(ValidationError, match="control type"):
        _row(control_type="mystery")


def test_control_type_compared(v2_design, tmp_path):
    nt_only = _write(tmp_path, "nt.csv", "guide_id,target_gene,perturbation_type\ng1,GATA1,crispri\nnt,non-targeting,control\n")
    report = compare_screens([v2_design, nt_only], names=["mixed", "nt"])
    ct = _var(report, "control_type")
    assert ct.values == {"mixed": ["non_targeting", "safe_targeting"], "nt": ["non_targeting"]}
    assert ct.status == "overlapping" and "damage" in ct.note


# --- 9. per-cell guide-assignment QC -----------------------------------------


def test_guide_assignment_fields():
    assert _row(guide_assignment="doublet").guide_assignment is GuideAssignment.MULTIPLET
    assert _row(n_guides_detected=0).guide_assignment is GuideAssignment.UNASSIGNED
    assert _row(n_guides_detected=3).guide_assignment is GuideAssignment.MULTIPLET
    assert _row(guide_confidence="0.9").guide_confidence == 0.9
    with pytest.raises(ValidationError):
        _row(guide_confidence="1.5")


def test_guide_qc_in_compare_weighted_by_cells(v2_design, good_design):
    report = compare_screens([v2_design, good_design], names=["v2", "v1"])
    qc = report.guide_qc["v2"]
    assert qc["n"] == 840 and qc["fractions"]["multiplet"] == round(30 / 840, 4)
    assert report.guide_qc["v1"] is None
    text = report.to_text()
    assert "Guide assignment in v2" in text and "not recorded for v1" in text


def test_guide_qc_from_cellranger_style_obs(tmp_path):
    obs = pd.DataFrame({"perturbation": ["MYC", "MYC", "control", "TP53"], "num_features": [1, 2, 1, 0]})
    obs.index = [f"c{i}" for i in range(4)]
    path = tmp_path / "cells.h5ad"
    ad.AnnData(X=np.zeros((4, 2), dtype=np.float32), obs=obs).write_h5ad(path)
    other = tmp_path / "other.h5ad"
    ad.AnnData(X=np.zeros((4, 2), dtype=np.float32), obs=obs.drop(columns="num_features")).write_h5ad(other)
    report = compare_screens([path, other])
    # num_features (Cell Ranger) -> n_guides_detected -> an inferred guide call per cell
    assert report.guide_qc["cells"]["fractions"] == {"single": 0.5, "multiplet": 0.25, "unassigned": 0.25}
    assert report.guide_qc["other"] is None
    assert any("not recorded for other" in line for line in report.summary)


# --- 7. per-field provenance -------------------------------------------------


def test_validate_reports_field_provenance(v2_design):
    report = validate_design(v2_design)
    assert report.ok and report.schema_version == 2
    prov = report.field_provenance
    assert prov["guide_id"]["status"] == "read"
    assert prov["timepoint"]["status"] == "guessed" and prov["timepoint"]["counts"] == {"guessed": 9}
    assert prov["moi"]["status"] == "curated" and "low MOI" in prov["moi"]["source"]
    assert prov["gem_well"]["status"] == "inferred"
    assert prov["control_type"]["counts"] == {"not_applicable": 7, "inferred": 1, "read": 1}
    assert prov["donor_id"]["status"] == "missing"
    assert prov["dose"]["status"] == "not_applicable"
    guessed = [w for w in report.warnings if w.column == "timepoint"]
    assert guessed and "guess" in guessed[0].message
    d = report.to_dict()
    assert d["field_provenance"]["timepoint"]["status"] == "guessed"
    assert "timepoint: guessed" in report.to_text()


def test_row_provenance_column_overrides_sidecar(tmp_path):
    p = _write(tmp_path, "d.csv", "guide_id,target_gene,perturbation_type,timepoint,timepoint_provenance\n"
               "g1,MYC,crispri,7d,read\ng2,TP53,crispri,7d,\nnt,non-targeting,control,,\n")
    (tmp_path / "d.fields.json").write_text(json.dumps({"fields": {"timepoint": {"status": "guessed", "source": "x"}}}))
    report = validate_design(p)
    assert report.field_provenance["timepoint"]["counts"] == {"read": 1, "guessed": 1, "missing": 1}


def test_bad_provenance_status_is_an_error(tmp_path):
    p = _write(tmp_path, "d.csv", "guide_id,target_gene,perturbation_type,timepoint,timepoint_provenance\n"
               "g1,MYC,crispri,7d,vibes\nnt,non-targeting,control,7d,read\n")
    report = validate_design(p)
    assert [(e.line, e.column) for e in report.errors] == [(2, "timepoint_provenance")]


def test_compare_says_when_a_value_is_a_guess(v2_design, tmp_path):
    other = tmp_path / "other.csv"
    df = pd.read_csv(v2_design, dtype=str, keep_default_na=False)
    df["timepoint"] = "4d"
    df = df.drop(columns="timepoint_provenance")
    df.to_csv(other, index=False)
    report = compare_screens([v2_design, other], names=["guessy", "measured"])
    tp = _var(report, "timepoint")
    assert tp.provenance == {"guessy": "guessed", "measured": "read"}
    assert tp.guessed == ["guessy"]
    assert "Caution: the timepoint for guessy" in tp.note and "is a guess" in tp.note
    assert report.to_dict()["guessed"] == {"timepoint": ["guessy"]}
    assert report.screens[0]["field_provenance"]["guessed"] == 1


def test_provenance_carried_through_export_and_trace(v2_design, tmp_path):
    out = tmp_path / "curated.h5ad"
    result = export(v2_design, out)
    m = result.manifest
    assert m["schema_version"] == SCHEMA_VERSION
    assert m["field_provenance"]["timepoint"]["status"] == "guessed"
    assert m["guessed_fields"] == {"timepoint": "secondary source, not checked against the paper"}
    assert [t["step"] for t in m["transformations"]][:2] == ["validate_design", "load_design"]  # already v2
    stored = ad.read_h5ad(out).uns[SLUG]
    assert stored["schema_version"] == 2 and json.loads(stored["field_provenance"])["moi"]["status"] == "curated"
    lineage = trace(out)
    assert lineage["guessed_fields"] == m["guessed_fields"]
    text = trace_to_text(lineage)
    assert "schema v2" in text and "guessed: timepoint (secondary source" in text
    # the exported h5ad keeps its provenance when compared again
    report = compare_screens([out, v2_design], names=["exported", "design"])
    assert _var(report, "timepoint").guessed == ["exported", "design"]
    assert json.loads(Path(str(out) + MANIFEST_SUFFIX).read_text())["guessed_fields"]


def test_anndata_without_stored_provenance_is_read_or_missing(k562_h5ad, hepg2_h5ad):
    report = compare_screens([k562_h5ad, hepg2_h5ad])
    assert _var(report, "cell_line").provenance == {"k562": "read", "hepg2": "read"}
    assert _var(report, "protocol").provenance == {"k562": "read", "hepg2": "read"}  # from uns
    assert not any(v.guessed for v in report.variables)


# --- schema versioning and the v1 -> v2 upgrade -----------------------------


def test_v1_files_load_and_report_their_version(good_design):
    report = validate_design(good_design)
    assert report.ok and report.schema_version == 1 and report.to_dict()["upgraded_to"] == 2
    assert any("schema v1" in i.message for i in report.issues if i.level == "info")
    table, rep = load_design(good_design)
    assert table.attrs["schema_version"] == 2 and rep.schema_version == 1


@pytest.mark.parametrize("value, msg", [("3", "not supported"), ("two", "integer")])
def test_unknown_schema_version_is_an_error(tmp_path, value, msg):
    p = _write(tmp_path, "d.csv", f"schema_version,guide_id,targets,perturbation_type\n{value},g1,MYC,crispri\n")
    report = validate_design(p)
    assert not report.ok and report.errors[0].column == "schema_version" and msg in report.errors[0].message


def test_mixed_schema_versions_are_an_error(tmp_path):
    p = _write(tmp_path, "d.csv", "schema_version,guide_id,targets,perturbation_type\n1,g1,MYC,crispri\n2,g2,TP53,crispri\n")
    assert "one value" in validate_design(p).errors[0].message


def test_upgrade_writes_a_v2_file(tmp_path):
    src = _write(tmp_path, "screen.csv", "guide_id,target_gene,perturbation_type,moi\n"
                 "g1,SET_KLF1,crispra,0.3\ng2,MYC,crispra,0.3\nnt,non-targeting,control,0.3\nsf,safe-targeting,control,0.3\n")
    (tmp_path / "screen.fields.json").write_text(json.dumps(
        {"fields": {"target_gene": {"status": "inferred", "source": "obs.perturbation"},
                    "moi": {"status": "n/a"}, "guide_id": {"status": "auto"}}}))
    result = upgrade_design(src)
    out = tmp_path / "screen.v2.csv"
    assert result["output"] == str(out) and result["from_version"] == 1 and result["to_version"] == 2
    up = pd.read_csv(out, dtype=str, keep_default_na=False)
    assert list(up.columns[:3]) == ["schema_version", "guide_id", "targets"] and "target_gene" not in up
    assert list(up["targets"]) == ["SET;KLF1", "MYC", "non-targeting", "safe-targeting"]
    assert list(up["control_type"]) == ["", "", "non_targeting", "safe_targeting"]
    assert list(up["control_type_provenance"]) == ["", "", "inferred", "inferred"]
    side = json.loads((tmp_path / "screen.v2.fields.json").read_text())
    assert side["schema_version"] == 2
    assert side["fields"]["targets"]["status"] == "inferred" and side["fields"]["guide_id"]["status"] == "read"
    report = validate_design(out)
    assert report.ok and report.schema_version == 2
    assert not [i for i in report.issues if "schema v1" in i.message or i.column == "target_gene"]
    assert report.field_provenance["targets"]["status"] == "inferred"
    assert report.field_provenance["control_type"]["counts"]["inferred"] == 2
    # same perturbations either way
    assert list(load_design_table(src)["target_gene"]) == list(load_design_table(out)["target_gene"])
    with pytest.raises(ValueError, match="overwrite"):
        upgrade_design(src, src)


def test_upgrade_cli(good_design, tmp_path, capsys):
    out = tmp_path / "k562.v2.csv"
    assert main(["upgrade", str(good_design), "-o", str(out)]) == 0
    assert "v1" in capsys.readouterr().out
    assert validate_design(out).schema_version == 2
    assert main(["upgrade", str(out), "-o", str(tmp_path / "again.csv"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["changes"] == ["already schema v2; copied unchanged"]


def test_gem_well_serves_as_batch_unit_for_models(tmp_path):
    p = _write(tmp_path, "d.csv", "guide_id,targets,perturbation_type,gem_well\ng1,MYC,crispri,gem1\nnt,non-targeting,control,gem2\n")
    report = validate_design(p)
    assert "sequencing_run_id" not in report.missing_model_metadata
    assert report.field_provenance["sequencing_run_id"]["status"] == "missing"  # still not recorded


def test_not_applicable_field_is_not_reported_missing(v2_design, tmp_path):
    line = tmp_path / "k562.csv"
    line.write_text("schema_version,guide_id,targets,perturbation_type,cell_line\n2,g1,GATA1,crispri,K562\n"
                    "2,nt,non-targeting,control,K562\n")
    (tmp_path / "k562.fields.json").write_text(json.dumps(
        {"fields": {"cell_type": {"status": "not_applicable", "note": "undifferentiated line"}}}))
    other = tmp_path / "ipsc.csv"
    df = pd.read_csv(v2_design, dtype=str, keep_default_na=False)
    df["cell_type"] = "iPSC"
    df.to_csv(other, index=False)
    report = compare_screens([v2_design, other, line], names=["neurons", "ipsc", "k562"])
    ct = _var(report, "cell_type")
    assert ct.status == "different" and ct.provenance["k562"] == "not_applicable"
    assert "Not applicable to k562 (undifferentiated line)" in ct.note

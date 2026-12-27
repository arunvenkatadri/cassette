from cassette.validate import validate_design


def _issues(report, level=None, line=None):
    return [i for i in report.issues if (level is None or i.level == level) and (line is None or i.line == line)]


def test_good_design_is_clean(good_design):
    report = validate_design(good_design)
    assert report.ok
    assert not report.warnings
    assert report.n_rows == 28
    assert report.missing_model_metadata == {}


def test_errors_reported_line_by_line(broken_design):
    report = validate_design(broken_design)
    assert not report.ok
    got = {(i.line, i.column) for i in report.errors}
    assert got == {
        (3, "guide_id"),
        (4, "perturbation_type"),
        (5, "moi"),
        (6, "timepoint"),
        (6, "replicate"),
        (6, "well"),
    }
    assert "required value is missing" in _issues(report, "error", 3)[0].message
    assert "crispr_magic" in _issues(report, "error", 4)[0].message


def test_missing_model_metadata_flagged(broken_design):
    report = validate_design(broken_design)
    # sequencing_run_id column is absent: one header warning, not one per row
    header = _issues(report, "warning", 1)
    assert [i.column for i in header] == ["sequencing_run_id"]
    # line 7 is valid but has no timepoint
    row7 = _issues(report, "warning", 7)
    assert row7 and "timepoint" in row7[0].message
    assert report.missing_model_metadata["timepoint"] == 1
    # rows with errors elsewhere still count: the column is absent from all 6 rows
    assert report.missing_model_metadata["sequencing_run_id"] == 6


def test_missing_required_column(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("guide_id,target_gene\ng1,MYC\n")
    report = validate_design(p)
    assert [(i.line, i.column) for i in report.errors] == [(1, "perturbation_type")]


def test_compound_rules(data_dir):
    report = validate_design(data_dir / "compound_design.csv")
    assert [(i.line, i.column) for i in report.errors] == [(3, "dose_unit")]
    # compound rows do not need MOI
    assert "moi" not in report.missing_model_metadata


def test_guide_with_two_targets(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text(
        "guide_id,target_gene,perturbation_type,pool_id\n"
        "g1,MYC,crispri,A\ng1,TP53,crispri,A\ng1,GATA1,crispri,B\nnt,non-targeting,control,A\n"
    )
    report = validate_design(p)
    errs = report.errors
    assert len(errs) == 1 and errs[0].line == 3 and "g1" in errs[0].message


def test_no_controls_warning(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("guide_id,target_gene,perturbation_type\ng1,MYC,crispri\n")
    report = validate_design(p)
    assert any("control" in i.message for i in report.warnings)


def test_unreadable_inputs(tmp_path):
    assert not validate_design(tmp_path / "nope.csv").ok
    empty = tmp_path / "empty.csv"
    empty.write_text("guide_id,target_gene,perturbation_type\n")
    assert not validate_design(empty).ok


def test_report_serialises(broken_design):
    d = validate_design(broken_design).to_dict()
    assert d["ok"] is False and d["n_errors"] == 6
    assert all({"level", "line", "column", "message"} <= set(i) for i in d["issues"])

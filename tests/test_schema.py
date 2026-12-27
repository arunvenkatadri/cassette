import pytest

from cassette._name import DISTRIBUTION, NAME
from cassette.schema import (
    DesignError,
    PerturbationType,
    ScreenDesignRow,
    load_design_table,
    normalise_column_name,
    parse_timepoint_hours,
)


def test_name_constants():
    assert NAME == "cassette"
    assert DISTRIBUTION == "cassette-bio"


@pytest.mark.parametrize(
    "raw, canonical",
    [("sgRNA", "guide_id"), ("Gene", "target_gene"), ("Cell Line", "cell_line"), ("seq-run", "sequencing_run_id"),
     ("MOI", "moi"), ("my_custom", "my_custom")],
)
def test_column_aliases(raw, canonical):
    assert normalise_column_name(raw) == canonical


@pytest.mark.parametrize("raw, hours", [("48h", 48), ("7d", 168), ("7 days", 168), ("90min", 1.5), ("2w", 336), (12, 12)])
def test_timepoint_parsing(raw, hours):
    assert parse_timepoint_hours(raw) == pytest.approx(hours)


def test_timepoint_rejects_garbage():
    with pytest.raises(ValueError):
        parse_timepoint_hours("later")


def test_row_normalisation():
    row = ScreenDesignRow.model_validate(
        {"guide_id": "g1", "target_gene": "MYC", "perturbation_type": "CRISPRi", "replicate": "rep2",
         "well": "b3", "moi": "NA", "timepoint": "2d"}
    )
    assert row.perturbation_type is PerturbationType.CRISPRI
    assert row.replicate == 2
    assert row.well == "B03"
    assert row.moi is None
    assert row.timepoint == 48


def test_control_detection():
    nt = ScreenDesignRow(guide_id="nt1", target_gene="Non-Targeting", perturbation_type="crispri")
    assert nt.is_control
    ctrl = ScreenDesignRow(guide_id="c", target_gene="X", perturbation_type="control")
    assert ctrl.is_control


def test_load_design_table_types_and_aliases(good_design, rpe1_design):
    df = load_design_table(good_design)
    assert len(df) == 28
    assert set(df["timepoint"]) == {168.0}
    assert df["is_control"].sum() == 4
    tsv = load_design_table(rpe1_design)  # TSV with synonym headers
    assert set(tsv["cell_line"]) == {"RPE1"}
    assert set(tsv["perturbation_type"]) == {"crispr_ko", "control"}


def test_load_design_table_raises_on_invalid(broken_design):
    with pytest.raises(DesignError) as exc:
        load_design_table(broken_design)
    assert exc.value.report.errors

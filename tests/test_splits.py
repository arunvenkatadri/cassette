import pandas as pd
import pytest

from cassette.io import load_screen
from cassette.splits import LeakageError, SplitResult, check_no_leakage, make_splits, split_frame


def _groups_per_split(obs, result):
    df = pd.DataFrame({"g": obs[result.group_column].astype(str), "s": result.assignments})
    return df.groupby("g")["s"].nunique()


def test_perturbation_holdout_on_design(good_design):
    result = make_splits(good_design, holdout_by="perturbation", test_fraction=0.34, seed=1)
    obs = load_screen(good_design).obs
    assert (_groups_per_split(obs[~obs.is_control], result) == 1).all()
    assert set(result.groups["test"]).isdisjoint(result.groups["train"])
    assert len(result.groups["test"]) == 2  # round(0.34 * 6)
    # controls kept in train
    assert set(result.assignments[obs.is_control]) == {"train"}
    assert result.groups["controls"] == ["non-targeting"]


def test_controls_can_be_excluded(good_design):
    result = make_splits(good_design, controls="exclude")
    obs = load_screen(good_design).obs
    assert result.assignments[obs.is_control].isna().all()


def test_deterministic_by_seed(good_design):
    a = make_splits(good_design, seed=3).groups
    b = make_splits(good_design, seed=3).groups
    assert a == b
    seeds = {tuple(make_splits(good_design, seed=s).groups["test"]) for s in range(10)}
    assert len(seeds) > 1


def test_donor_holdout_on_h5ad(k562_h5ad):
    result = make_splits(k562_h5ad, holdout_by="donor", test_fraction=0.34)
    obs = load_screen(k562_h5ad).obs
    assert (_groups_per_split(obs, result) == 1).all()
    assert len(result.groups["test"]) == 1 and len(result.groups["train"]) == 2
    # controls are not special when holding out donors: they follow their donor
    assert "controls" not in result.groups


def test_cell_line_holdout():
    obs = pd.DataFrame(
        {"cell_line": ["K562"] * 4 + ["RPE1"] * 4 + ["HepG2"] * 4, "target_gene": ["MYC", "TP53", "nt", "X"] * 3}
    )
    result = split_frame(obs, holdout_by="cell_line", test_fraction=0.3)
    test_line = result.groups["test"][0]
    assert (result.assignments[obs.cell_line == test_line] == "test").all()
    assert (result.assignments[obs.cell_line != test_line] == "train").all()


def test_validation_split(good_design):
    result = make_splits(good_design, test_fraction=0.34, val_fraction=0.17)
    assert len(result.groups["val"]) == 1
    all_groups = result.groups["train"] + result.groups["val"] + result.groups["test"]
    assert len(all_groups) == len(set(all_groups)) == 6


def test_missing_group_values_rejected():
    obs = pd.DataFrame({"donor_id": ["D1", "D2", None, "D3"], "target_gene": ["A", "B", "C", "D"]})
    with pytest.raises(ValueError, match="no donor_id"):
        split_frame(obs, holdout_by="donor")


def test_missing_column_and_bad_fractions(good_design):
    with pytest.raises(ValueError, match="donor"):
        make_splits(good_design, holdout_by="donor")
    with pytest.raises(ValueError):
        make_splits(good_design, test_fraction=0.6, val_fraction=0.5)


def test_too_few_groups():
    obs = pd.DataFrame({"cell_line": ["K562", "K562"]})
    with pytest.raises(ValueError, match="not enough"):
        split_frame(obs, holdout_by="cell_line")


def test_leakage_checker_catches_leak():
    obs = pd.DataFrame({"target_gene": ["A", "A", "B"]})
    bad = SplitResult("perturbation", "target_gene", 0, pd.Series(["train", "test", "train"]), {})
    with pytest.raises(LeakageError, match="A"):
        check_no_leakage(obs, bad)


def test_write_formats(good_design, tmp_path):
    result = make_splits(good_design)
    for suffix in (".csv", ".tsv", ".parquet", ".json"):
        out = result.write(tmp_path / f"s{suffix}")
        assert out.exists() and out.stat().st_size > 0
    frame = pd.read_csv(tmp_path / "s.csv")
    assert list(frame.columns) == ["id", "split"] and frame["id"].iloc[0] == "row2"

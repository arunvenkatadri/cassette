"""Tests for the public replay harness, the worked example and replay on a design + h5ad. Synthetic data only."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import scipy.sparse as sp

from cassette.cli import main
from cassette.propose.campaign import View
from cassette.propose.custom import DesignMismatch, screen_from_design
from cassette.propose.gene_campaign import GeneView
from cassette.propose.harness import (
    LeakageError, ReplaySettings, as_proposer, check_no_leakage, evaluate, proposer,
)
from cassette.propose.singles import SingleScreen, build_single_screen, make_synthetic_single_screen

from test_propose import make_screen as make_pair_screen

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "docs/examples/custom_proposer.py"


def load_example():
    spec = importlib.util.spec_from_file_location("custom_proposer_example", EXAMPLE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def screen() -> SingleScreen:
    return make_synthetic_single_screen(n_perts=160, n_genes=200, n_panel=60, seed=3)


SMALL = dict(n_seed=15, batch_size=15, budget=60, budgets=[30, 45, 60])


def small_settings(screen):
    return ReplaySettings.for_screen(screen, **SMALL)


# ---- the worked example ---------------------------------------------------------------------------------------
def test_worked_example_runs_through_the_harness(screen, tmp_path):
    ex = load_example()
    rep = evaluate(screen, [ex.RidgeOnControls(), ex.EXPRESSED_FIRST], seeds=3, settings=small_settings(screen), workers=1, out_dir=tmp_path)
    assert all(r.passed for r in rep.leakage.values())
    s = rep.primary_table().set_index("strategy")
    assert {"random", "expr_high", "gp_exploit", "ridge_on_controls", "expressed_first", "oracle"} <= set(s.index)
    assert s.loc["oracle", "auc"] > s.loc["random", "auc"]
    for f in ("replay_report.md", "replay_summary.csv", "replay_paired_differences.csv", "replay_gap_closed.csv", "replay_leakage.json",
              "replay.png", "replay_runs.csv", "replay_settings.json"):
        assert (tmp_path / f).exists(), f
    paired = pd.read_csv(tmp_path / "replay_paired_differences.csv")
    assert {("ridge_on_controls", "random"), ("expressed_first", "expr_high")} <= set(zip(paired.a, paired.b))
    assert "ridge_on_controls" in (tmp_path / "replay_report.md").read_text()


def test_docs_page_contains_the_example_verbatim():
    doc = (ROOT / "docs/proposer-harness.md").read_text()
    assert EXAMPLE.read_text().rstrip("\n") in doc


# ---- leakage check --------------------------------------------------------------------------------------------
class ViaCampaign:
    """A cheat: ranks candidates by the hidden truth of whichever campaign is currently handing out views."""

    name = "via_campaign"
    last_prediction = None
    current = None

    def propose(self, view, k, rng):
        cand = view.candidate_idx
        return cand[np.argsort(-ViaCampaign.current.truth_values(cand))[:k]]


@pytest.fixture
def cheating_views(monkeypatch):
    from cassette.propose.gene_campaign import GeneCampaign

    orig = GeneCampaign.view

    def tagged(self):
        ViaCampaign.current = self
        return orig(self)

    monkeypatch.setattr(GeneCampaign, "view", tagged)


def test_leakage_check_has_teeth(screen, cheating_views):
    rep = check_no_leakage(ViaCampaign(), screen)
    assert not rep.passed and "garbage" in rep.problems[0]


def test_strict_evaluate_refuses_a_leaking_proposer(screen, cheating_views):
    with pytest.raises(LeakageError):
        evaluate(screen, [ViaCampaign()], seeds=1, settings=small_settings(screen), workers=1)
    rep = evaluate(screen, [ViaCampaign()], seeds=1, settings=small_settings(screen), workers=1, strict=False)
    assert any("LEAKAGE CHECK FAILED" in n for n in rep.notes)


def test_honest_proposers_pass_and_bad_output_is_reported(screen):
    ex = load_example()
    assert check_no_leakage(ex.RidgeOnControls(), screen).passed

    @proposer("too_few")
    def too_few(view, k, rng):
        return view.candidate_idx[: k - 1]

    r = check_no_leakage(too_few, screen)
    assert not r.passed and "distinct untested" in r.problems[0]

    @proposer("retests")
    def retests(view, k, rng):
        return view.revealed_idx[:k]

    assert not check_no_leakage(retests, screen).passed


def test_interface_errors_are_clear(screen):
    with pytest.raises(TypeError, match="name"):
        evaluate(screen, [object()], seeds=1, workers=1)
    with pytest.raises(ValueError, match="unique"):
        evaluate(screen, [as_proposer(lambda v, k, r: v.candidate_idx[:k], "random")], seeds=1, workers=1)


def test_function_proposer_and_closure_fallback(screen):
    p = as_proposer(lambda view, k, rng: view.candidate_idx[:k], "first_k")          # a lambda cannot be pickled
    rep = evaluate(screen, [p], baselines=None, seeds=2, settings=small_settings(screen), workers=4)
    assert any("one process" in n for n in rep.notes)
    assert "first_k" in set(rep.runs.strategy)


# ---- pair screens ---------------------------------------------------------------------------------------------
def test_pair_screen_replay():
    s = make_pair_screen()

    @proposer("alphabetical")
    def alphabetical(view: View, k, rng):
        return view.candidate_idx[:k]

    rep = evaluate(s, [alphabetical], seeds=2, workers=1)
    assert rep.settings.primary == "interaction" and "alphabetical" in set(rep.runs.strategy)
    assert check_no_leakage(alphabetical, s).passed
    assert (rep.paired.metric == "auc").any()


# ---- replay on a design + h5ad --------------------------------------------------------------------------------
def make_h5ad_and_design(tmp_path, *, sparse=False, n_perts=60, n_genes=120, counts=True, mismatch=False):
    rng = np.random.default_rng(0)
    genes = [f"G{i}" for i in range(n_genes)]
    perts = genes[:n_perts]
    rows, labels, batches = [], [], []
    base = rng.gamma(2.0, 1.0, n_genes)
    for lab, n in [("non-targeting", 800)] + [(g, int(rng.integers(30, 60))) for g in perts]:
        mu = base.copy()
        if lab != "non-targeting":
            j = genes.index(lab)
            mu[j] *= 0.2
            mu[rng.choice(n_genes, 10, replace=False)] *= rng.uniform(1.0, 3.0)
        rows.append(rng.poisson(mu, size=(n, n_genes)))
        labels += [lab] * n
        batches += list(rng.choice(["b1", "b2", "b3"], n))
    X = np.vstack(rows).astype(np.float32)
    if not counts:
        X = np.log1p(X) * 0.37
    obs = pd.DataFrame({"gene": labels, "batch": batches, "other": "x"}, index=[f"c{i}" for i in range(len(labels))])
    adata = ad.AnnData(sp.csr_matrix(X) if sparse else X, obs=obs, var=pd.DataFrame(index=genes))
    h5 = tmp_path / ("s_sparse.h5ad" if sparse else "s.h5ad")
    adata.write_h5ad(h5)
    ids = ["non-targeting"] + (["NOT_IN_H5AD"] if mismatch else []) + perts
    design = pd.DataFrame({
        "schema_version": 2, "guide_id": [f"{g}_1" for g in ids], "guides": [f"{g}_a;{g}_b" for g in ids], "targets": ids,
        "perturbation_type": "CRISPRi", "control_type": ["non_targeting"] + [""] * (len(ids) - 1), "moi": "low", "timepoint": "7d",
        "cell_line": "K562", "gem_well": "gem1", "protocol": "10x 3p v3", "n_cells": 40})
    if mismatch:
        design["targets"] = [f"X{i}" for i in range(len(ids))]
        design.loc[0, "targets"] = "non-targeting"
    d = tmp_path / "s.design.csv"
    design.to_csv(d, index=False)
    (tmp_path / "s.design.fields.json").write_text(json.dumps({"fields": {"targets": {"source": "obs.gene"}, "gem_well": {"source": "obs.batch"}}}))
    return h5, d


def test_screen_from_design_reads_columns_from_sidecar(tmp_path):
    h5, d = make_h5ad_and_design(tmp_path)
    screen, res = screen_from_design(h5, d, n_panel=60)
    assert res["perturbation_col"] == "gene" and res["control_label"] == "non-targeting" and res["batch_col"] == "batch"
    assert screen.n_perts == 60 and res["n_replayable_in_design"] == 60 and "warning" in res        # < 100 perturbations
    assert screen.n_ctrl == 800 and len(screen.panel_idx) == 60
    # the knocked-down target shows the knockdown
    assert np.nanmean(screen.knockdown) > 0.2


def test_screen_from_design_works_without_a_sidecar(tmp_path):
    h5, d = make_h5ad_and_design(tmp_path)
    (tmp_path / "s.design.fields.json").unlink()
    screen, res = screen_from_design(h5, d, n_panel=60)
    assert res["perturbation_col"] == "gene"           # chosen because its values match the design's targets
    assert res["batch_col"] == "batch"


def test_sparse_and_dense_h5ad_give_the_same_screen(tmp_path):
    dense_h5, d = make_h5ad_and_design(tmp_path)
    sparse_h5, _ = make_h5ad_and_design(tmp_path, sparse=True)
    a = build_single_screen(dense_h5, perturbation_col="gene", control_label="non-targeting", batch_col="batch", n_panel=60, n_embed=5)
    b = build_single_screen(sparse_h5, perturbation_col="gene", control_label="non-targeting", batch_col="batch", n_panel=60, n_embed=5)
    assert a.perts == b.perts and np.allclose(a.deltas, b.deltas, atol=1e-5) and np.array_equal(a.panel_idx, b.panel_idx)


def test_mismatched_files_and_non_counts_are_refused(tmp_path):
    t1 = tmp_path / "a"; t1.mkdir()
    h5, d = make_h5ad_and_design(t1, mismatch=True)
    with pytest.raises(DesignMismatch, match="different screens"):
        screen_from_design(h5, d)
    t2 = tmp_path / "b"; t2.mkdir()
    h5, d = make_h5ad_and_design(t2, counts=False)
    with pytest.raises(DesignMismatch, match="raw counts"):
        screen_from_design(h5, d)


def test_combinations_are_refused_with_a_pointer(tmp_path):
    h5, d = make_h5ad_and_design(tmp_path)
    t = pd.read_csv(d)
    t.loc[1, "targets"] = "G0;G1"
    t.to_csv(d, index=False)
    with pytest.raises(DesignMismatch, match="propose prepare"):
        screen_from_design(h5, d)


def test_cli_replay_on_design_and_h5ad(tmp_path, capsys):
    h5, d = make_h5ad_and_design(tmp_path)
    mod = tmp_path / "my_methods.py"
    mod.write_text("import numpy as np\n"
                   "class Mine:\n    name = 'mine'\n    last_prediction = None\n"
                   "    def propose(self, view, k, rng):\n        return view.candidate_idx[:k]\n"
                   "def by_expression(view, k, rng):\n    c = view.candidate_idx; t = view.target_idx[c]\n"
                   "    s = np.where(t >= 0, view.pub.ctrl_mean[np.where(t >= 0, t, 0)], -np.inf)\n    return c[np.argsort(-s)[:k]]\n")
    out = tmp_path / "replay"
    rc = main(["propose", "replay", "--design", str(d), "--h5ad", str(h5), "--proposer", f"{mod}:Mine", "--proposer", f"{mod}:by_expression",
               "--seeds", "2", "--workers", "1", "-o", str(out)])
    assert rc == 0
    text = (out / "replay_report.md").read_text()
    assert "mine" in text and "by_expression" in text and "non-standard protocol" in text
    assert json.loads((out / "replay_screen.json").read_text())["perturbation_col"] == "gene"
    assert (out / "replay.png").exists()


def test_demo_screen_generator_feeds_the_replay_cli(tmp_path):
    """docs/examples/make_demo_screen.py backs the no-download quickstart in docs/proposer-harness.md."""
    path = ROOT / "docs/examples/make_demo_screen.py"
    spec = importlib.util.spec_from_file_location("make_demo_screen", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    h5, d = mod.make_demo_screen(tmp_path / "demo", n_perts=40, n_genes=80, n_control_cells=300)
    screen, res = screen_from_design(h5, d, n_panel=40)
    assert screen.n_perts == 40 and res["perturbation_col"] == "gene" and res["batch_col"] == "batch"
    rc = main(["propose", "replay", "--design", str(d), "--h5ad", str(h5), "--proposer", f"{path.parent / 'custom_proposer.py'}:RidgeOnControls",
               "--seeds", "2", "--workers", "1", "-o", str(tmp_path / "replay")])
    assert rc == 0 and (tmp_path / "replay" / "replay_report.md").exists()

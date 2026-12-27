"""Tests for the single-gene (Replogle-style) proposer benchmark. Synthetic data only."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from cassette.cli import main
from cassette.propose import gene_benchmark as GB
from cassette.propose.gene_campaign import GeneCampaign, GeneView, run_gene_campaign
from cassette.propose.gene_features import (
    corrected_magnitude, gene_features, noise_floor, objective_value, public_from_screen, response_features,
)
from cassette.propose.gene_strategies import GPMagnitude, default_gene_strategies, gene_variant_strategies
from cassette.propose.singles import SingleScreen, make_synthetic_single_screen


@pytest.fixture(scope="module")
def screen() -> SingleScreen:
    return make_synthetic_single_screen()


def make_campaign(screen, n_seed=20, seed=0, test_fraction=0.2):
    rng = np.random.default_rng(seed)
    perm = rng.permutation(screen.n_perts)
    n_test = int(test_fraction * screen.n_perts)
    test, pool = np.sort(perm[:n_test]), np.sort(perm[n_test:])
    return GeneCampaign(screen, rng.choice(len(pool), n_seed, replace=False), pool, test)


ALL = default_gene_strategies() + gene_variant_strategies()


# ---- noise-corrected magnitude ------------------------------------------------------------------------
def test_noise_floor_shrinks_with_cells(screen):
    pub = public_from_screen(screen)
    f = noise_floor(pub, np.array([10, 100, 1000]))
    assert f[0] > f[1] > f[2] > 0


def test_corrected_magnitude_removes_pure_noise():
    rng = np.random.default_rng(0)
    s = make_synthetic_single_screen()
    pub = public_from_screen(s)
    n = 50
    noise = rng.normal(size=(2000, len(pub.panel_idx))) * (pub.ctrl_sd[pub.panel_idx] / np.sqrt(n))
    raw = np.linalg.norm(noise, axis=1)
    corr = corrected_magnitude(noise, np.full(2000, n), pub)
    assert np.mean(raw) > 3 * np.mean(corr)          # raw norm is dominated by noise; corrected is near zero
    assert (corr >= 0).all()


# ---- information barrier ------------------------------------------------------------------------------
def test_view_has_only_revealed_profiles(screen):
    camp = make_campaign(screen)
    v = camp.view()
    assert v.revealed_deltas.shape[0] == 20 == len(v.revealed_n_cells)
    assert not np.shares_memory(v.revealed_deltas, camp._deltas)
    assert v.n_pool == screen.n_perts - int(0.2 * screen.n_perts)       # held-out genes are not even listed
    held_out = {screen.perts[i] for i in camp._test}
    assert not held_out & set(v.genes)
    assert set(v.candidate_idx).isdisjoint(set(v.revealed_idx))


def test_campaign_validation(screen):
    camp = make_campaign(screen)
    with pytest.raises(ValueError):
        camp.reveal(camp._revealed[:1])
    with pytest.raises(ValueError):
        camp.reveal(np.array([camp.n_pool]))
    with pytest.raises(ValueError):
        camp.reveal(np.array([0, 0]))


@pytest.mark.parametrize("strategy", ALL, ids=lambda s: s.name)
def test_no_strategy_touches_unrevealed_or_heldout_data(screen, strategy):
    """Garbage in every unrevealed and held-out profile / cell count must not change proposals or predictions."""
    camp = make_campaign(screen, seed=3)
    for rnd in range(3):
        garbage = camp.scrambled_copy(np.random.default_rng(50 + rnd))
        assert not np.allclose(garbage._deltas, camp._deltas)
        v1, v2 = camp.view(), garbage.view()
        assert np.array_equal(v1.revealed_deltas, v2.revealed_deltas)
        p1 = strategy.propose(v1, 8, np.random.default_rng([rnd, 1]))
        pred1 = getattr(strategy, "last_prediction", None)
        p2 = strategy.propose(v2, 8, np.random.default_rng([rnd, 1]))
        pred2 = getattr(strategy, "last_prediction", None)
        assert np.array_equal(p1, p2), f"{strategy.name} proposal depends on unrevealed data"
        if pred1 is not None:
            assert all(np.allclose(a, b) for a, b in zip(pred1, pred2))
        camp.reveal(p1)


def test_leakage_check_has_teeth(screen):
    class Cheater:
        name = "cheater"
        last_prediction = None

        def __init__(self, campaign):
            self.c = campaign

        def propose(self, view, k, rng):
            cand = view.candidate_idx
            return cand[np.argsort(-self.c.truth_values(cand))[:k]]

    camp = make_campaign(screen)
    garbage = camp.scrambled_copy(np.random.default_rng(1))
    assert not np.array_equal(Cheater(camp).propose(camp.view(), 8, None), Cheater(garbage).propose(garbage.view(), 8, None))


def test_features_depend_only_on_controls_and_revealed(screen):
    camp = make_campaign(screen)
    garbage = camp.scrambled_copy(np.random.default_rng(2))
    v1, v2 = camp.view(), garbage.view()
    tidx = np.concatenate([v1.target_idx, camp.test_target_idx()])
    assert np.allclose(v1.features(tidx), v2.features(tidx))


def test_response_features_ignore_candidate_own_profile(screen):
    """A candidate's features come from other perturbations' effect on its target, not from its own profile."""
    camp = make_campaign(screen)
    v = camp.view()
    base = v.features(v.target_idx)
    cand = v.candidate_idx[0]
    camp._deltas[camp._pool[cand]] += 10.0                 # change its unrevealed profile
    assert np.allclose(camp.view().features(v.target_idx), base)


# ---- loop + metrics -----------------------------------------------------------------------------------
def test_run_campaign_respects_budget_and_seed_set(screen):
    strat = default_gene_strategies()
    t1 = run_gene_campaign(screen, strat[0], 5, n_seed=15, batch_size=10, budget=45, evaluate=False)
    t2 = run_gene_campaign(screen, strat[1], 5, n_seed=15, batch_size=10, budget=45, evaluate=False)
    assert t1.experiments == [15, 25, 35, 45] and len(t1.order_global) == 45 == len(set(t1.order_global))
    assert t1.order_global[:15] == t2.order_global[:15]                      # same seed set for every strategy
    assert not set(t1.order_global) & set(np.setdiff1d(np.arange(screen.n_perts), t1.pool_global))   # no held-out gene proposed


def test_evaluator_scores_heldout_and_untested(screen):
    tr = run_gene_campaign(screen, default_gene_strategies()[0], 1, n_seed=20, batch_size=20, budget=60)
    assert len(tr.model_eval) == 3
    e = tr.model_eval[-1]
    for k in ("test_rel_err", "test_rel_err_denoised", "untested_rel_err", "test_mean_gene_corr", "test_rel_err_baseline_mean"):
        assert np.isfinite(e[k])
    assert e["test_rel_err_denoised"] < e["test_rel_err_baseline_mean"] + 0.3


def test_model_beats_random_on_structured_synthetic():
    s = make_synthetic_single_screen(n_perts=200, n_genes=200, n_panel=80, seed=4)
    kw = dict(n_seed=30, batch_size=20, budget=110, evaluate=False)
    flags = GB.hit_flags(s)["corr_decile"]
    auc = {}
    for strat in (default_gene_strategies()[0], GPMagnitude("gp", "mean", name="gp_exploit")):
        vals = []
        for seed in range(4):
            tr = run_gene_campaign(s, strat, seed, **kw)
            x, found, avail = GB._hit_curve(tr, flags)
            vals.append(GB._auc(x, found / avail))
        auc[strat.name] = np.mean(vals)
    assert auc["gp_exploit"] > auc["random"]


def test_hit_flags_quantiles(screen):
    f = GB.hit_flags(screen)
    assert f["corr_decile"].sum() <= f["corr_quartile"].sum()
    assert abs(f["raw_decile"].mean() - 0.1) < 0.02 and abs(f["raw_quartile"].mean() - 0.25) < 0.02


def test_diagnostics_report_confounding(screen):
    d = GB.screen_diagnostics(screen)
    for k in ("spearman_raw_magnitude_vs_n_cells", "spearman_corrected_vs_knockdown", "noise_floor_share_of_raw_sq_median"):
        assert k in d and np.isfinite(d[k])


def test_screen_roundtrip(tmp_path, screen):
    screen.save(tmp_path / "s.npz")
    b = SingleScreen.load(tmp_path / "s.npz")
    assert b.perts == screen.perts and np.allclose(b.deltas, screen.deltas) and b.notes == screen.notes


def test_cli_benchmark_replogle(tmp_path, screen, monkeypatch):
    """End to end on the synthetic screen with a shrunken protocol."""
    monkeypatch.setitem(GB.PROTOCOL_GENES, "n_seed_genes", 15)
    monkeypatch.setitem(GB.PROTOCOL_GENES, "batch_size", 15)
    monkeypatch.setitem(GB.PROTOCOL_GENES, "budget", 45)
    monkeypatch.setitem(GB.PROTOCOL_GENES, "budgets_checked", [15, 30, 45])
    npz = tmp_path / "s.npz"
    screen.save(npz)
    out = tmp_path / "res"
    res = GB.run_benchmark_genes(screen, out, n_seeds=2, workers=1, include_variants=False)
    for f in ("genes_hit_summary.csv", "genes_error_summary.csv", "genes_hit_paired_differences.csv",
              "genes_calibration_profile.csv", "benchmark_replogle2022.json", "benchmark_replogle2022.png"):
        assert (out / f).exists(), f
    assert json.loads((out / "benchmark_replogle2022.json").read_text())["meta"]["n_seeds_run"] == 2
    s = pd.read_csv(out / "genes_hit_summary.csv")
    assert {"random", "expr_high", "gp_ucb", "gp_uncertainty", "oracle"} <= set(s.strategy)

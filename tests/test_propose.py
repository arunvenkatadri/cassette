"""Tests for the experiment proposer. Synthetic data only; nothing is downloaded."""

from __future__ import annotations

import json

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import scipy.sparse as sp

from cassette.cli import main
from cassette.propose import metrics as M
from cassette.propose.campaign import Campaign, View, run_campaign
from cassette.propose.data import PairScreen, screen_from_adata
from cassette.propose.features import build_features, feature_names
from cassette.propose.objectives import effect_magnitude, hit_mask, interaction_strength, objective_values
from cassette.propose.strategies import ModelStrategy, default_strategies, variant_strategies


def make_screen(n_genes=10, n_pairs=30, n_panel=40, seed=0) -> PairScreen:
    rng = np.random.default_rng(seed)
    genes = [f"G{i}" for i in range(n_genes)]
    singles = rng.normal(size=(n_genes, n_panel)) * rng.uniform(0.3, 3, size=(n_genes, 1))
    all_pairs = [(genes[i], genes[j]) for i in range(n_genes) for j in range(i + 1, n_genes)]
    chosen = [all_pairs[i] for i in rng.choice(len(all_pairs), n_pairs, replace=False)]
    chosen.sort()
    idx = {g: i for i, g in enumerate(genes)}
    strength = rng.uniform(0, 2, size=n_genes)   # genes differ in how interactive they are
    pairs = np.vstack([singles[idx[a]] + singles[idx[b]] + rng.normal(size=n_panel) * (strength[idx[a]] + strength[idx[b]])
                       for a, b in chosen])
    return PairScreen("synthetic", [f"p{i}" for i in range(n_panel)], genes, singles, np.full(n_genes, 100),
                      chosen, pairs, np.full(len(chosen), 80), 500)


@pytest.fixture(scope="module")
def screen() -> PairScreen:
    return make_screen()


ALL_STRATEGIES = default_strategies() + variant_strategies()


# ---- objectives ---------------------------------------------------------------------------------------
def test_objective_definitions():
    a, b = np.array([[1.0, 0.0]]), np.array([[0.0, 2.0]])
    pair = np.array([[1.0, 2.0]])
    assert interaction_strength(pair, a, b)[0] == pytest.approx(0.0)           # exactly additive
    assert interaction_strength(pair + [3.0, 4.0], a, b)[0] == pytest.approx(5.0)
    assert effect_magnitude(np.array([[3.0, 4.0]]))[0] == pytest.approx(5.0)


def test_hits_are_top_quartile():
    v = np.arange(100.0)
    h = hit_mask(v)
    assert h.sum() == 25 and v[h].min() == 75


def test_objective_values_use_hidden_pairs(screen):
    v = objective_values(screen, "interaction")
    assert v.shape == (screen.n_pairs,) and (v > 0).all()


# ---- information barrier ------------------------------------------------------------------------------
def test_view_holds_only_revealed_profiles(screen):
    camp = Campaign(screen, "interaction", np.array([0, 1, 2]))
    view = camp.view()
    assert view.revealed_profiles.shape[0] == 3
    for hidden in range(3, screen.n_pairs):
        assert not any(np.array_equal(row, screen.pairs[hidden]) for row in view.revealed_profiles)
    # copies, not views onto the hidden truth
    assert not np.shares_memory(view.revealed_profiles, camp._truth)
    assert not np.shares_memory(view.singles, screen.singles)
    assert set(view.candidate_idx) == set(range(3, screen.n_pairs))


def test_campaign_rejects_repeats_and_out_of_pool(screen):
    camp = Campaign(screen, "interaction", np.array([0]))
    with pytest.raises(ValueError):
        camp.reveal(np.array([0]))
    with pytest.raises(ValueError):
        camp.reveal(np.array([1, 1]))
    with pytest.raises(ValueError):
        camp.reveal(np.array([screen.n_pairs]))


@pytest.mark.parametrize("strategy", ALL_STRATEGIES, ids=lambda s: s.name)
@pytest.mark.parametrize("objective", ["interaction", "magnitude"])
def test_no_strategy_touches_unrevealed_data(screen, strategy, objective):
    """Replace every unrevealed profile and value with garbage: proposals and predictions must not change."""
    rng = np.random.default_rng(3)
    camp = Campaign(screen, objective, rng.choice(screen.n_pairs, 6, replace=False))
    for rnd in range(4):
        garbage = camp.scrambled_copy(np.random.default_rng(99 + rnd))
        assert not np.allclose(garbage._truth, camp._truth)    # the scramble really changed hidden rows
        view_real, view_garbage = camp.view(), garbage.view()
        assert np.array_equal(view_real.revealed_profiles, view_garbage.revealed_profiles)
        picks_real = strategy.propose(view_real, 4, np.random.default_rng([rnd, 1]))
        pred_real = getattr(strategy, "last_prediction", None)
        picks_garbage = strategy.propose(view_garbage, 4, np.random.default_rng([rnd, 1]))
        pred_garbage = getattr(strategy, "last_prediction", None)
        assert np.array_equal(picks_real, picks_garbage), f"{strategy.name} proposal depends on unrevealed data"
        if pred_real is not None:
            for x, y in zip(pred_real, pred_garbage):
                assert np.allclose(x, y)
        camp.reveal(picks_real)


def test_leakage_check_has_teeth(screen):
    """A strategy that reads the hidden truth must fail the same invariance check."""

    class Cheater:
        name = "cheater"
        last_prediction = None

        def __init__(self, campaign):
            self.campaign = campaign

        def propose(self, view, k, rng):
            cand = view.candidate_idx
            return cand[np.argsort(-self.campaign._values[cand])[:k]]

    camp = Campaign(screen, "interaction", np.array([0, 1, 2, 3, 4, 5]))
    garbage = camp.scrambled_copy(np.random.default_rng(1))
    real = Cheater(camp).propose(camp.view(), 4, None)
    scrambled = Cheater(garbage).propose(garbage.view(), 4, None)
    assert not np.array_equal(real, scrambled)


def test_leave_one_out_features_do_not_see_own_label(screen):
    camp = Campaign(screen, "interaction", np.arange(10))
    view = camp.view()
    base = build_features(view)
    # change the measured profile of revealed pair 0; its own row's revealed-pair features must not move
    bumped = View(view.objective, view.panel, view.single_genes, view.singles, view.pair_genes, view.revealed_idx,
                  view.revealed_profiles + np.where(np.arange(10)[:, None] == 0, 5.0, 0.0))
    other = build_features(bumped)
    te_cols = [feature_names().index(c) for c in ("te_min", "te_max", "te_sum")]
    assert np.allclose(base[0][te_cols], other[0][te_cols])
    assert not np.allclose(base[1:, te_cols], other[1:, te_cols])   # other rows do use it, via shared genes


def test_embedding_uses_singles_only(screen):
    camp = Campaign(screen, "interaction", np.arange(5))
    f1 = build_features(camp.view())
    camp.reveal(np.arange(5, 12))
    f2 = build_features(camp.view())
    cols = [feature_names().index(c) for c in ("norm_sum", "cosine", "emb_sum0", "emb_absdiff0")]
    assert np.allclose(f1[:, cols], f2[:, cols])


# ---- campaign behaviour -------------------------------------------------------------------------------
def test_campaign_runs_to_exhaustion_and_beats_nothing_by_accident(screen):
    tr = run_campaign(screen, default_strategies()[0], "interaction", 0, n_seed=6, batch_size=5)
    assert tr.experiments[0] == 6 and tr.experiments[-1] == screen.n_pairs
    assert tr.hits[-1] == tr.n_hits_total
    assert sorted(tr.order) == list(range(screen.n_pairs))
    assert all(b >= a for a, b in zip(tr.hits, tr.hits[1:]))


def test_same_seed_gives_same_seed_set_for_every_strategy(screen):
    first = [run_campaign(screen, s, "interaction", 7, n_seed=6, batch_size=5, max_rounds=0).order for s in default_strategies()]
    assert all(o == first[0] for o in first)


def test_greedy_singles_beats_random_when_singles_drive_interaction():
    rng = np.random.default_rng(0)
    genes = [f"G{i}" for i in range(12)]
    scale = rng.uniform(0.2, 3, 12)
    singles = rng.normal(size=(12, 30)) * scale[:, None]
    prs = [(genes[i], genes[j]) for i in range(12) for j in range(i + 1, 12)][:50]
    idx = {g: i for i, g in enumerate(genes)}
    pairs = np.vstack([singles[idx[a]] + singles[idx[b]] + rng.normal(size=30) * (scale[idx[a]] + scale[idx[b]]) * 0.5
                       for a, b in prs])
    scr = PairScreen("t", [f"p{i}" for i in range(30)], genes, singles, np.full(12, 50), prs, pairs, np.full(50, 50), 100)
    strat = {s.name: s for s in default_strategies()}
    auc = {n: np.mean([M.curve_auc(run_campaign(scr, strat[n], "interaction", sd, n_seed=5, batch_size=5)) for sd in range(6)])
           for n in ("random", "top_singles")}
    assert auc["top_singles"] > auc["random"] + 0.1


# ---- metrics ------------------------------------------------------------------------------------------
def test_metrics_on_known_curve():
    from cassette.propose.campaign import Trace
    t = Trace("x", "interaction", 0, 10, 5, 10, experiments=[10, 15, 20, 25], hits=[0, 5, 8, 10])
    assert M.experiments_to_recall(t, 0.5) == 15
    assert M.experiments_to_recall(t, 0.8) == 20
    assert M.hits_at_budget(t, 20) == 0.8
    assert 0 < M.curve_auc(t) < 1
    mean, lo, hi = M.mean_ci([1, 2, 3, 4, 5])
    assert lo < mean < hi and mean == 3


def test_calibration_summary_on_calibrated_gaussian():
    rng = np.random.default_rng(0)
    sd = rng.uniform(0.5, 2, 4000)
    mu = rng.normal(size=4000)
    y = mu + rng.normal(size=4000) * sd
    preds = [{"round": 0, "idx": np.arange(4000), "mu": mu, "sigma": sd, "y": y, "picked": np.zeros(4000, bool)}]
    s = M.calibration_summary(preds)
    assert abs(s["coverage68"] - 0.68) < 0.03 and abs(s["coverage95"] - 0.95) < 0.02
    assert abs(s["mean_z2"] - 1) < 0.1 and s["spearman_sd_abs_err"] > 0.2
    rel = M.reliability_table(preds)
    assert all(abs(r["pred_sd"] - r["rms_error"]) / r["pred_sd"] < 0.15 for r in rel)


# ---- data preparation ---------------------------------------------------------------------------------
def make_adata(pair_scale=1.0, seed=0):
    rng = np.random.default_rng(seed)
    n_genes = 60
    labels = ["control"] * 80 + ["A"] * 40 + ["B"] * 40 + ["C"] * 40 + ["A_B"] * 30 + ["B_C"] * 30
    X = rng.poisson(2.0, size=(len(labels), n_genes)).astype(np.float32)
    lab = np.array(labels)
    X[lab == "A", :5] += 6
    X[lab == "A_B", 55:] += 8 * pair_scale     # only pair cells light up these genes
    obs = pd.DataFrame({"perturbation": labels, "good_coverage": True}, index=[f"c{i}" for i in range(len(labels))])
    var = pd.DataFrame(index=[f"g{i}" for i in range(n_genes)])
    return ad.AnnData(sp.csr_matrix(X), obs=obs, var=var)


def test_gene_panel_ignores_pair_cells():
    s1 = screen_from_adata(make_adata(1.0), n_panel=20, min_cells=10)
    s2 = screen_from_adata(make_adata(5.0), n_panel=20, min_cells=10)   # pair cells differ, everything else the same
    assert s1.panel == s2.panel
    assert np.allclose(s1.singles, s2.singles)
    assert not np.allclose(s1.pairs, s2.pairs)
    assert s1.single_genes == ["A", "B", "C"] and s1.pair_genes == [("A", "B"), ("B", "C")]


def test_pairs_without_both_singles_are_dropped():
    a = make_adata()
    keep = (a.obs.perturbation != "C").to_numpy()
    s = screen_from_adata(a[keep].copy(), n_panel=20, min_cells=10)
    assert s.pair_genes == [("A", "B")] and s.notes["dropped_pairs_without_singles"] == 1


def test_screen_roundtrip(tmp_path, screen):
    screen.save(tmp_path / "s.npz")
    back = PairScreen.load(tmp_path / "s.npz")
    assert back.pair_genes == screen.pair_genes and np.allclose(back.pairs, screen.pairs) and back.panel == screen.panel


# ---- CLI + benchmark smoke ----------------------------------------------------------------------------
def test_cli_benchmark_and_suggest(tmp_path, screen, capsys):
    npz = tmp_path / "s.npz"
    screen.save(npz)
    out = tmp_path / "res"
    assert main(["propose", "benchmark", str(npz), "-o", str(out), "--seeds", "2", "--workers", "1", "--no-variants"]) == 0
    for f in ("summary.csv", "runs.csv", "paired_differences.csv", "hit_curves.csv", "calibration.csv",
              "benchmark_norman2019.json", "benchmark_norman2019.png"):
        assert (out / f).exists(), f
    summary = pd.read_csv(out / "summary.csv")
    assert set(summary.strategy) >= {"random", "top_singles", "model_exploit", "model_ucb", "oracle"}
    assert summary[(summary.strategy == "random") & (summary.objective == "interaction")].auc.iloc[0] < \
        summary[(summary.strategy == "oracle") & (summary.objective == "interaction")].auc.iloc[0]
    assert json.loads((out / "benchmark_norman2019.json").read_text())["meta"]["n_seeds_run"] == 2
    capsys.readouterr()
    tested = tmp_path / "tested.txt"
    tested.write_text("\n".join(screen.pair_names()[:8]))
    assert main(["propose", "suggest", str(npz), "--tested", str(tested), "-k", "3", "--json"]) == 0
    sug = json.loads(capsys.readouterr().out)
    assert len(sug["propose"]) == 3 and not set(sug["propose"]) & set(screen.pair_names()[:8])
    assert main(["propose", "suggest", str(npz), "--tested", str(tested), "-k", "2", "--strategy", "top_singles"]) == 0

"""Tests for the prior-knowledge features, strategies and benchmark. Synthetic data only; nothing is downloaded."""

from __future__ import annotations

import gzip
import io
import json
import pickle
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from cassette.propose import gene_benchmark as GB
from cassette.propose import knowledge_benchmark as KBM
from cassette.propose.gene_campaign import GeneCampaign, evaluate_profile_model
from cassette.propose.knowledge import (
    PMID_REPLOGLE, KnowledgeBase, _safe_unpickle, build_knowledge_base, make_synthetic_knowledge,
)
from cassette.propose.knowledge_strategies import (
    CLEAN_SOURCES, GPKnowledge, KBComposite, KBRule, knowledge_ablations, knowledge_models, knowledge_objective_b, knowledge_rules,
)
from cassette.propose.singles import make_synthetic_single_screen


@pytest.fixture(scope="module")
def screen():
    return make_synthetic_single_screen()


@pytest.fixture(scope="module")
def kb(screen):
    return make_synthetic_knowledge(screen.perts, seed=1)


def make_campaign(screen, kb, n_seed=20, seed=0):
    rng = np.random.default_rng(seed)
    perm = rng.permutation(screen.n_perts)
    n_test = int(0.2 * screen.n_perts)
    test, pool = np.sort(perm[:n_test]), np.sort(perm[n_test:])
    return GeneCampaign(screen, rng.choice(len(pool), n_seed, replace=False), pool, test, kb=kb)


ALL = knowledge_rules() + knowledge_models() + knowledge_ablations() + knowledge_objective_b()


# ---- information barrier ---------------------------------------------------------------------------------
@pytest.mark.parametrize("strategy", ALL, ids=lambda s: s.name)
def test_knowledge_strategies_do_not_touch_hidden_data(screen, kb, strategy):
    """Garbage in every unrevealed and held-out profile and cell count must not change what a knowledge strategy proposes."""
    camp = make_campaign(screen, kb, seed=3)
    for rnd in range(2):
        garbage = camp.scrambled_copy(np.random.default_rng(70 + rnd))
        assert garbage.kb is kb
        p1 = strategy.propose(camp.view(), 8, np.random.default_rng([rnd, 1]))
        pred1 = getattr(strategy, "last_prediction", None)
        p2 = strategy.propose(garbage.view(), 8, np.random.default_rng([rnd, 1]))
        pred2 = getattr(strategy, "last_prediction", None)
        assert np.array_equal(p1, p2), f"{strategy.name} proposal depends on unrevealed data"
        if pred1 is not None:
            assert all(np.allclose(a, b) for a, b in zip(pred1, pred2))
        camp.reveal(p1)


def test_knowledge_features_are_static_gene_lookups(screen, kb):
    camp = make_campaign(screen, kb)
    v1, v2 = camp.view(), camp.scrambled_copy(np.random.default_rng(5)).view()
    names = list(v1.genes) + camp.test_names()
    tidx = np.concatenate([v1.target_idx, camp.test_target_idx()])
    assert np.allclose(v1.features_with(tidx, names, sources=CLEAN_SOURCES), v2.features_with(tidx, names, sources=CLEAN_SOURCES))
    only_k = v1.features_with(tidx, names, use_control=False, use_response=False, sources=("go", "string"))
    assert np.allclose(only_k, kb.features(names, ["go", "string"]))      # a pure function of the gene names
    # changing a candidate's own hidden profile cannot change its features
    cand = v1.candidate_idx[0]
    base = v1.features_with(v1.target_idx, v1.genes, sources=CLEAN_SOURCES)
    camp._deltas[camp._pool[cand]] += 10.0
    assert np.allclose(camp.view().features_with(v1.target_idx, v1.genes, sources=CLEAN_SOURCES), base)


def test_view_without_knowledge_base_raises(screen):
    camp = make_campaign(screen, None)
    with pytest.raises(ValueError):
        KBRule("r", "string_degree", 1).propose(camp.view(), 5, np.random.default_rng(0))


def test_knowledge_evaluator_runs_and_original_is_unchanged(screen, kb):
    camp = make_campaign(screen, kb, n_seed=30)
    base, _ = evaluate_profile_model(camp, seed=1)
    base2, _ = evaluate_profile_model(camp, seed=1, sources=None)
    assert base == base2
    k, cal = evaluate_profile_model(camp, seed=1, sources=CLEAN_SOURCES)
    assert np.isfinite(k["test"]["rel_err_denoised"]) and k["test"]["rel_err_denoised"] != base["test"]["rel_err_denoised"]
    assert len(cal["test"]["sd"]) == len(camp._test)


def test_existing_strategies_are_unaffected_by_a_knowledge_base(screen, kb):
    """The knowledge base is optional state on the campaign; existing strategies ignore it and give identical picks."""
    from cassette.propose.gene_strategies import ExprHigh, GPMagnitude

    for strat in (ExprHigh(), GPMagnitude("gp", "mean", name="gp_exploit")):
        a = strat.propose(make_campaign(screen, None, seed=2).view(), 8, np.random.default_rng(0))
        b = strat.propose(make_campaign(screen, kb, seed=2).view(), 8, np.random.default_rng(0))
        assert np.array_equal(a, b)


def test_cheating_knowledge_is_flagged_by_the_audit(screen):
    """A 'knowledge base' derived from the screen's own outcome is invisible to the leakage test but not to the audit."""
    from cassette.propose.gene_features import corrected_magnitude, public_from_screen

    truth = corrected_magnitude(screen.profiles(), screen.n_cells, public_from_screen(screen))
    bad = make_synthetic_knowledge(screen.perts)
    bad.scalars["complex_max_size"] = truth.astype(float)
    diag = KBM.knowledge_diagnostics(screen, bad)
    assert "complex_max_size" in KBM.flag_suspect_sources(diag)
    good = make_synthetic_knowledge(screen.perts, seed=9)
    assert not KBM.flag_suspect_sources(KBM.knowledge_diagnostics(screen, good))


# ---- heuristics ------------------------------------------------------------------------------------------
def test_rules_rank_by_their_score_and_put_unknowns_last(screen, kb):
    camp = make_campaign(screen, kb)
    v = camp.view()
    kb2 = make_synthetic_knowledge(screen.perts, seed=1)
    cand = v.candidate_idx
    kb2.scalars["string_degree"][kb2.rows([v.genes[cand[0]]])[0]] = np.nan
    camp2 = make_campaign(screen, kb2)
    picks = KBRule("h", "string_degree", +1).propose(camp2.view(), len(cand), np.random.default_rng(0))
    assert picks[-1] == cand[0]                                     # unknown gene ranked last
    deg = kb.scalar("string_degree", [v.genes[i] for i in cand])
    top = KBRule("h", "string_degree", +1).propose(v, 5, np.random.default_rng(0))
    assert np.all(np.isin(kb.scalar("string_degree", [v.genes[i] for i in top]), np.sort(deg)[-8:]))
    low = KBRule("h", "depmap_all_mean", -1).propose(v, 3, np.random.default_rng(0))      # lowest first
    assert kb.scalar("depmap_all_mean", [v.genes[i] for i in low]).max() <= np.sort(kb.scalar("depmap_all_mean", [v.genes[i] for i in cand]))[4]


def test_composite_is_deterministic_and_uses_expression(screen, kb):
    v = make_campaign(screen, kb).view()
    c = KBComposite("c", [("string_degree", 1), ("expr", 1)])
    assert np.array_equal(c.propose(v, 6, np.random.default_rng(0)), c.propose(v, 6, np.random.default_rng(1)))
    assert len(set(c.propose(v, 6, np.random.default_rng(0)))) == 6


def test_ablation_strategies_cover_each_source():
    names = {s.name for s in knowledge_ablations()}
    for src in CLEAN_SOURCES:
        assert f"gpk_with_{src}" in names and f"gpk_without_{src}" in names
    assert {"gpk_noresp", "gpk_only", "gpk_exploit_depmap_all"} <= names
    only = [s for s in knowledge_ablations() if s.name == "gpk_only"][0]
    assert not only.use_control and not only.use_response


# ---- building from raw files ------------------------------------------------------------------------------
def _write_fixture(root: Path) -> None:
    (root / "go").mkdir(parents=True); (root / "complexportal").mkdir(); (root / "string").mkdir()
    (root / "reactome").mkdir(); (root / "depmap").mkdir(); (root / "genept").mkdir()
    rng = np.random.default_rng(0)
    genes = [f"G{i}" for i in range(40)]
    rows = []
    for i, g in enumerate(genes):
        for t in (f"GO:{i % 4 + 1:07d}", f"GO:{(i % 3) + 5:07d}"):
            rows.append(["UniProtKB", f"P{i:05d}", g, "enables", t, "PMID:1", "IDA", "", "F", "", f"OLD{i}", "protein", "taxon:9606", "20200101", "X", "", ""])
    rows.append(["UniProtKB", "P00000", "G0", "enables", "GO:0000009", f"PMID:{PMID_REPLOGLE}", "IDA", "", "F", "", "OLD0", "protein", "taxon:9606", "20200101", "X", "", ""])
    rows.append(["UniProtKB", "P00001", "G1", "NOT|enables", "GO:0000009", "PMID:2", "IDA", "", "F", "", "OLD1", "protein", "taxon:9606", "20200101", "X", "", ""])
    with gzip.open(root / "go/goa_human.gaf.gz", "wt") as f:
        f.write("!gaf-version: 2.2\n" + "\n".join("\t".join(r) for r in rows) + "\n")
    obo = "format-version: 1.2\n"
    for t in range(1, 10):
        obo += f"\n[Term]\nid: GO:{t:07d}\nname: t{t}\n" + (f"is_a: GO:{1:07d}\n" if t > 1 else "")
    (root / "go/go-basic.obo").write_text(obo)
    hdr = "#Complex ac\tRecommended name\tAliases for complex\tTaxonomy identifier\tIdentifiers (and stoichiometry) of molecules in complex\tEvidence Code\tExperimental evidence\tGo Annotations\tCross references\tDescription\tComplex properties\tComplex assembly\tLigand\tDisease\tAgonist\tAntagonist\tComment\tSource\tExpanded participant list"
    c1 = "\t".join(["CPX-1", "c1", "-", "9606", "P00000(1)|P00001(1)|P00002(1)", "-", "-", "-", "pubmed:111(see-also)", "-", "-", "-", "-", "-", "-", "-", "-", "-", "P00000(1)|P00001(1)|P00002(1)"])
    c2 = "\t".join(["CPX-2", "c2", "-", "9606", "P00003(1)|P00004(1)", "-", "-", "-", f"pubmed:{PMID_REPLOGLE}(see-also)", "-", "-", "-", "-", "-", "-", "-", "-", "-", "P00003(1)|P00004(1)"])
    (root / "complexportal/9606.tsv").write_text(hdr + "\n" + c1 + "\n" + c2 + "\n")
    info = "#string_protein_id\tpreferred_name\tprotein_size\tannotation\n" + "".join(f"9606.ENSP{i}\tG{i}\t100\tx\n" for i in range(40))
    with gzip.open(root / "string/9606.protein.info.v12.0.txt.gz", "wt") as f:
        f.write(info)
    ch = "protein1 protein2 neighborhood fusion cooccurence coexpression experimental database textmining combined_score\n"
    for i in range(1, 12):
        ch += f"9606.ENSP0 9606.ENSP{i} 0 0 0 0 900 0 0 900\n"            # G0 is a hub through experimental evidence
    for i in range(20, 30):
        ch += f"9606.ENSP1 9606.ENSP{i} 0 0 0 950 0 0 900 980\n"          # G1's edges are coexpression/textmining only -> dropped
    with gzip.open(root / "string/9606.protein.links.detailed.v12.0.txt.gz", "wt") as f:
        f.write(ch)
    gmt = "".join(f"path{p}\tR-HSA-{p}\t" + "\t".join(f"G{i}" for i in range(p, p + 14)) + "\n" for p in range(0, 20, 3))
    with zipfile.ZipFile(root / "reactome/ReactomePathways.gmt.zip", "w") as z:
        z.writestr("ReactomePathways.gmt", gmt)
    cols = [f"{g} ({i})" for i, g in enumerate(genes[:30])]
    ids = ["ACH-1", "ACH-2", "ACH-3", "ACH-4", "ACH-5", "ACH-6"]
    eff = pd.DataFrame(rng.normal(size=(6, 30)), index=ids, columns=cols)
    eff.iloc[:, 0] = [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0]                  # G0 essential everywhere
    eff.iloc[0, 1] = -3.0                                                  # G1 essential only in the K562 row
    eff.index.name = ""
    eff.to_csv(root / "depmap/CRISPRGeneEffect.csv")
    model = pd.DataFrame({"ModelID": ids, "StrippedCellLineName": ["K562", "KU812", "HEL", "A549", "MCF7", "HELA"],
                          "CellLineName": ["K-562", "KU812", "HEL", "A549", "MCF7", "HeLa"],
                          "OncotreeLineage": ["Myeloid", "Myeloid", "Myeloid", "Lung", "Breast", "Cervix"]})
    model.to_csv(root / "depmap/Model.csv", index=False)
    emb = {g: rng.normal(size=16).astype(np.float64) for g in genes}
    with zipfile.ZipFile(root / "genept/GenePT_emebdding_v2.zip", "w") as z:
        z.writestr("GenePT_emebdding_v2/GenePT_gene_embedding_ada_text.pickle", pickle.dumps(emb))
        z.writestr("GenePT_emebdding_v2/NCBI_summary_of_genes.json", json.dumps({"G0": "a K562 study", "G1": "plain text"}))


def test_build_from_raw_files(tmp_path):
    _write_fixture(tmp_path)
    cfg = {"go_terms_size": (2, 100), "go_dims": 3, "reactome_terms_size": (2, 100), "reactome_dims": 3, "string_min_score": 0.4,
           "string_dims": 3, "string_channels": ["neighborhood", "fusion", "cooccurence", "experimental", "database"],
           "depmap_dims": 2, "depmap_dependent_threshold": -0.5, "genept_dims": 3}
    kb = build_knowledge_base(tmp_path, cfg)
    a = kb.meta["audit"]
    assert a["go_rows_citing_replogle2022"] == 1 and a["complex_citing_replogle2022"] == 1
    assert a["string_edges_only_supported_by_coexpression_or_textmining"] == 10           # G1's ten edges (the fixture lists one direction per edge)
    assert a["genept_summaries_mentioning_K562"] == 1
    assert a["depmap_removed_lines_clean"] == ["HEL", "K-562", "KU812"]
    # the coexpression/textmining-only edges are not in the network: G1 has no edges, G0 is the hub
    deg = {g: kb.scalar("string_degree", [g])[0] for g in ("G0", "G1", "G5")}
    assert deg["G0"] == 11 and deg["G1"] == 1          # G1 keeps only the hub edge
    # complex portal: the complex citing the Replogle paper was dropped; the remaining one has 3 members
    assert kb.scalar("complex_max_size", ["G0"])[0] == 3 and np.isnan(kb.scalar("complex_max_size", ["G3"])[0])
    # DepMap: G1 only looks essential in the K562 row; the clean variant (K562 + myeloid removed) must not see it
    assert kb.scalar("depmap_all_mean", ["G1"])[0] < kb.scalar("depmap_nomyeloid_mean", ["G1"])[0] - 0.3
    assert kb.scalar("depmap_k562_only", ["G1"])[0] == -3.0
    # synonym lookup (GAF synonym column holds OLD<i>)
    assert kb.rows(["OLD7"])[0] == kb.rows(["G7"])[0] >= 0
    # unknown genes: zero features, no crash
    f = kb.features(["G0", "NOT_A_GENE"], ["go", "depmap"])
    assert f.shape[0] == 2 and np.allclose(f[1], 0)
    kb.save(tmp_path / "kb.npz")
    kb2 = KnowledgeBase.load(tmp_path / "kb.npz")
    assert np.allclose(kb2.features(["G0", "G5"], list(kb.blocks)), kb.features(["G0", "G5"], list(kb.blocks)), atol=1e-5)


def test_pickle_loader_refuses_code():
    class Evil:
        def __reduce__(self):
            import os
            return (os.system, ("echo pwned",))

    with pytest.raises(pickle.UnpicklingError):
        _safe_unpickle(pickle.dumps({"a": Evil()}))
    assert _safe_unpickle(pickle.dumps({"a": np.arange(3.0)}))["a"].tolist() == [0.0, 1.0, 2.0]


def test_fetch_script_pins_every_file():
    import importlib.util

    spec = importlib.util.spec_from_file_location("fetch_knowledge", Path(__file__).resolve().parent.parent / "scripts/fetch_knowledge_sources.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for key, s in m.SOURCES.items():
        assert s["licence"] and s["version"], key
        for name, url, sha, size in s["files"]:
            assert url.startswith("https://") and len(sha) == 64 and size > 0, (key, name)


# ---- the benchmark end to end on a shrunken protocol --------------------------------------------------------
def test_run_benchmark_knowledge_end_to_end(tmp_path, screen, kb, monkeypatch):
    for k, v in {"n_seed_genes": 15, "batch_size": 15, "budget": 45, "budgets_checked": [15, 30, 45]}.items():
        monkeypatch.setitem(GB.PROTOCOL_GENES, k, v)
    monkeypatch.setattr(KBM, "BUDGETS", [15, 30, 45])
    old = tmp_path / "old"
    GB.run_benchmark_genes(screen, old, n_seeds=2, workers=1, include_variants=False)
    out = tmp_path / "new"
    res = KBM.run_benchmark_knowledge(screen, kb, out, old, n_seeds=2, workers=1)
    for f in ("know_hit_table.csv", "know_hit_paired.csv", "know_gap_closed.csv", "know_error_summary.csv", "know_reproducibility.csv",
              "benchmark_knowledge.json", "benchmark_knowledge.png"):
        assert (out / f).exists(), f
    t = res["table"]
    assert {"random", "gpk_exploit", "h_composite", "gp_exploit", "oracle", "gpk_without_go"} <= set(t.strategy)
    # strategies re-run to get the knowledge evaluator reproduce the committed run exactly
    assert (res["repro"].filter(like="max_abs_diff").to_numpy() < 1e-9).all()
    ev = res["err_summary"]
    assert {"", "k_", "kall_"} <= set(ev.evaluator) and "gpk_uncertainty" in set(ev[ev.evaluator == "k_"].strategy)
    assert (res["paired"].metric == "auc").any()
    assert json.loads((out / "benchmark_knowledge.json").read_text())["meta"]["n_seeds_run"] == 2


def test_stale_trace_cache_is_not_reused(tmp_path, screen, kb, monkeypatch):
    """A traces cache written for other seeds (here an empty one) must be ignored and rewritten, not silently reported."""
    import pickle

    for k, v in {"n_seed_genes": 15, "batch_size": 15, "budget": 45, "budgets_checked": [15, 30, 45]}.items():
        monkeypatch.setitem(GB.PROTOCOL_GENES, k, v)
    monkeypatch.setattr(KBM, "BUDGETS", [15, 30, 45])
    old = tmp_path / "old"
    GB.run_benchmark_genes(screen, old, n_seeds=1, workers=1, include_variants=False)
    cache = tmp_path / "traces.pkl"
    cache.write_bytes(pickle.dumps([]))
    KBM.run_benchmark_knowledge(screen, kb, tmp_path / "new", old, n_seeds=1, workers=1, traces_cache=cache)
    assert {t.seed for t in pickle.loads(cache.read_bytes())} == {0}


def test_shuffled_knowledge_control(tmp_path, screen, kb, monkeypatch):
    from cassette.propose.knowledge import shuffled_copy

    sk = shuffled_copy(kb, seed=1)
    g = list(screen.perts[:5])
    assert not np.allclose(sk.features(g, ["go"]), kb.features(g, ["go"]))
    assert np.allclose(np.sort(sk.blocks["go"], axis=0), np.sort(kb.blocks["go"], axis=0))       # same values, wrong genes
    assert sk.meta["shuffled"] and sk.genes == kb.genes
    for k, v in {"n_seed_genes": 15, "batch_size": 15, "budget": 45, "budgets_checked": [15, 30, 45]}.items():
        monkeypatch.setitem(GB.PROTOCOL_GENES, k, v)
    monkeypatch.setattr(KBM, "BUDGETS", [15, 30, 45])
    old, new = tmp_path / "old", tmp_path / "new"
    GB.run_benchmark_genes(screen, old, n_seeds=2, workers=1, include_variants=False)
    KBM.run_benchmark_knowledge(screen, kb, new, old, n_seeds=2, workers=1)
    res = KBM.run_controls(screen, kb, new, old, n_seeds=2, workers=1)
    assert {"gpk_exploit_shuffled", "h_composite_shuffled", "ridgek_exploit", "rfk_exploit"} <= set(res["summary"].strategy)
    assert ("gpk_exploit", "gpk_exploit_shuffled") in set(zip(res["paired"].a, res["paired"].b))

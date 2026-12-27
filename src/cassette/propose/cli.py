"""``cassette propose ...`` subcommands (registered lazily from cassette.cli)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def add_subparser(sub) -> None:
    p = sub.add_parser("propose", help="experiment proposer: retrospective benchmark and next-batch suggestions")
    psub = p.add_subparsers(dest="propose_command", required=True)

    q = psub.add_parser("prepare", help="build a pair-screen table (.npz) from an .h5ad with single and paired perturbations")
    q.add_argument("h5ad")
    q.add_argument("-o", "--output", required=True, help="output .npz")
    q.add_argument("--name", default="screen")
    q.add_argument("--panel", type=int, default=2000, help="number of highly variable genes kept (default 2000)")
    q.add_argument("--perturbation-col", default="perturbation")
    q.add_argument("--control-label", default="control")
    q.set_defaults(func=_cmd_prepare)

    q = psub.add_parser("benchmark", help="replay the discovery loop on a historical pair screen and compare strategies")
    q.add_argument("screen", help="pair-screen .npz from `propose prepare`, or the Norman 2019 .h5ad")
    q.add_argument("-o", "--output", default="results/propose", help="output directory (default results/propose)")
    q.add_argument("--seeds", type=int, default=None, help="number of random seeds (default: protocol value, 30)")
    q.add_argument("--workers", type=int, default=None)
    q.add_argument("--no-variants", action="store_true", help="skip the secondary model variants")
    q.set_defaults(func=_cmd_benchmark)

    q = psub.add_parser("benchmark-genes", help="replay 'which gene to perturb next' on a single-perturbation screen (Replogle 2022)")
    q.add_argument("screen", help="single-screen .npz, or the Replogle K562 essential .h5ad (cached as .npz under data/propose/)")
    q.add_argument("-o", "--output", default="results/propose")
    q.add_argument("--seeds", type=int, default=None, help="number of random seeds (default: protocol value, 30)")
    q.add_argument("--workers", type=int, default=None)
    q.add_argument("--no-variants", action="store_true")
    q.set_defaults(func=_cmd_benchmark_genes)

    q = psub.add_parser("benchmark-knowledge", help="does public prior knowledge help the gene proposer? (Replogle 2022; needs the knowledge base)")
    q.add_argument("screen", help="single-screen .npz, or the Replogle K562 essential .h5ad")
    q.add_argument("--kb", default="data/knowledge/kb.npz", help="knowledge base from scripts/build_knowledge_base.py")
    q.add_argument("-o", "--output", default="results/propose", help="directory holding the committed genes_*.csv and receiving know_*.csv")
    q.add_argument("--seeds", type=int, default=None)
    q.add_argument("--workers", type=int, default=None)
    q.set_defaults(func=_cmd_benchmark_knowledge)

    q = psub.add_parser("replay", help="replay a screen against your own proposer (and baselines) with intervals, plot and leakage check")
    src = q.add_argument_group("screen: either a Cassette design + its h5ad of raw counts, or a prepared table")
    src.add_argument("--design", help="Cassette design file (CSV/TSV) of the screen")
    src.add_argument("--h5ad", help="the h5ad of raw counts that the design describes")
    src.add_argument("--screen", help="prepared single-screen .npz or pair-screen .npz instead of --design/--h5ad")
    src.add_argument("--perturbation-col", help="obs column with the perturbation (default: read from the design's sidecar, else matched by labels)")
    src.add_argument("--control-label", help="control label in that column (default: the design's control labels)")
    src.add_argument("--batch-col", help="obs column with the batch / GEM group (default: from the sidecar, else none)")
    src.add_argument("--gene-symbol-col", help="var column holding gene symbols if var_names are not symbols")
    q.add_argument("--proposer", action="append", default=[], metavar="MODULE:NAME",
                   help="your proposer: a class (called without arguments), an instance or a function(view, k, rng); repeatable. "
                        "A path works too: ./my_proposer.py:Name")
    q.add_argument("--kb", help="knowledge base .npz (scripts/build_knowledge_base.py); exposed to proposers as view.kb and adds knowledge baselines")
    q.add_argument("--seeds", type=int, default=10, help="random starts (default 10; the published benchmarks use 30)")
    q.add_argument("--n-seed", type=int, help="seed experiments (default: scaled to the screen)")
    q.add_argument("--batch-size", type=int)
    q.add_argument("--budget", type=int)
    q.add_argument("--untested-error", action="store_true", help="also score prediction of held-out genes (slower)")
    q.add_argument("--no-baselines", action="store_true")
    q.add_argument("--workers", type=int, default=None)
    q.add_argument("-o", "--output", default="results/replay")
    q.set_defaults(func=_cmd_replay)

    q = psub.add_parser("suggest", help="propose the next batch from a pair-screen table and the pairs already tested")
    q.add_argument("screen", help="pair-screen .npz")
    q.add_argument("--tested", help="text/CSV file with one tested pair per line, e.g. KLF1_BAK1 (default: none, uses a random seed set)")
    q.add_argument("--strategy", default="model_ucb",
                   choices=["random", "top_singles", "model_exploit", "model_ucb"])
    q.add_argument("--objective", default="interaction", choices=["interaction", "magnitude"])
    q.add_argument("-k", "--batch-size", type=int, default=5)
    q.add_argument("--seed", type=int, default=0)
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=_cmd_suggest)


def _load_screen(path: str):
    from .data import PairScreen, load_norman

    if path.endswith(".npz"):
        return PairScreen.load(path)
    if path.endswith(".h5ad"):
        return load_norman(path, cache=Path("data/propose/norman2019.npz"))
    raise ValueError("expected a .npz pair-screen table or the Norman 2019 .h5ad")


def _cmd_prepare(args: argparse.Namespace) -> int:
    import anndata as ad

    from .data import screen_from_adata

    adata = ad.read_h5ad(args.h5ad)
    screen = screen_from_adata(adata, name=args.name, perturbation_col=args.perturbation_col,
                               control_label=args.control_label, n_panel=args.panel)
    screen.save(args.output)
    print(f"wrote {args.output}: {len(screen.single_genes)} singles, {screen.n_pairs} pairs, {len(screen.panel)} panel genes")
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    from .benchmark import run_benchmark

    screen = _load_screen(args.screen)
    res = run_benchmark(screen, args.output, n_seeds=args.seeds, workers=args.workers, include_variants=not args.no_variants)
    agg = res["agg"]
    for obj, g in agg.groupby("objective"):
        print(f"\nobjective: {obj}")
        print(g[["strategy", "auc", "auc_lo", "auc_hi", "to50", "to80"]].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\nresults written to {args.output}")
    return 0


def _cmd_suggest(args: argparse.Namespace) -> int:
    import numpy as np

    from .campaign import Campaign
    from .strategies import default_strategies

    screen = _load_screen(args.screen)
    names = screen.pair_names()
    if args.tested:
        text = Path(args.tested).read_text().replace(",", "\n").split()
        tested = []
        for t in text:
            if t not in names:
                raise ValueError(f"unknown pair {t!r}; use names like {names[0]}")
            tested.append(names.index(t))
    else:
        tested = list(np.random.default_rng([args.seed, 0]).choice(screen.n_pairs, size=10, replace=False))
    camp = Campaign(screen, args.objective, np.array(tested, dtype=int))
    strat = {s.name: s for s in default_strategies()}[args.strategy]
    view = camp.view()
    k = min(args.batch_size, len(view.candidate_idx))
    picks = strat.propose(view, k, np.random.default_rng([args.seed, 1]))
    out = {"strategy": strat.name, "objective": args.objective, "n_tested": len(tested),
           "propose": [names[i] for i in picks]}
    if getattr(strat, "last_prediction", None) is not None:
        idx, mu, sd = strat.last_prediction
        lookup = dict(zip(idx.tolist(), zip(mu.tolist(), sd.tolist())))
        out["predicted"] = {names[i]: {"mean": lookup[int(i)][0], "sd": lookup[int(i)][1]} for i in picks}
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"{strat.name} ({args.objective}); {len(tested)} pairs tested so far. Next batch:")
        for n in out["propose"]:
            extra = f"  predicted {out['predicted'][n]['mean']:.2f} +/- {out['predicted'][n]['sd']:.2f}" if "predicted" in out else ""
            print(f"  {n}{extra}")
    return 0


def _cmd_benchmark_genes(args: argparse.Namespace) -> int:
    from .gene_benchmark import run_benchmark_genes
    from .singles import SingleScreen, load_replogle

    screen = SingleScreen.load(args.screen) if args.screen.endswith(".npz") else load_replogle(args.screen)
    res = run_benchmark_genes(screen, args.output, n_seeds=args.seeds, workers=args.workers, include_variants=not args.no_variants)
    agg = res["agg"]
    print(agg[agg.hitdef == "corr_decile"][["strategy", "auc", "auc_lo", "auc_hi", "hits@500"]].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\nresults written to {args.output}")
    return 0


def _cmd_benchmark_knowledge(args: argparse.Namespace) -> int:
    from .knowledge import KnowledgeBase
    from .knowledge_benchmark import run_benchmark_knowledge
    from .singles import SingleScreen, load_replogle

    screen = SingleScreen.load(args.screen) if args.screen.endswith(".npz") else load_replogle(args.screen)
    res = run_benchmark_knowledge(screen, KnowledgeBase.load(args.kb), args.output, args.output, n_seeds=args.seeds, workers=args.workers)
    t = res["table"]
    print(t[t.hitdef == "corr_decile"][["strategy", "auc", "auc_lo", "auc_hi", "enrich@500"]].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\nresults written to {args.output}")
    return 0


def load_proposer(spec: str):
    """``module:Name`` or ``path/to/file.py:Name`` -> proposer (class is instantiated, function is wrapped)."""
    import importlib
    import importlib.util
    import sys

    from .harness import as_proposer

    mod_name, _, attr = spec.partition(":")
    if not attr:
        raise ValueError(f"--proposer expects MODULE:NAME, got {spec!r}")
    if mod_name.endswith(".py") or "/" in mod_name:
        path = Path(mod_name).resolve()
        sys.path.insert(0, str(path.parent))
        s = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(s)
        sys.modules[path.stem] = mod
        s.loader.exec_module(mod)
    else:
        sys.path.insert(0, str(Path.cwd()))
        mod = importlib.import_module(mod_name)
    obj = getattr(mod, attr)
    if isinstance(obj, type):
        obj = obj()
    if not hasattr(obj, "propose"):
        obj = as_proposer(obj, attr)
    return obj


def _cmd_replay(args: argparse.Namespace) -> int:
    from .custom import screen_from_design
    from .data import PairScreen
    from .harness import ReplaySettings, evaluate
    from .knowledge import KnowledgeBase
    from .singles import SingleScreen

    resolution = None
    if args.design and args.h5ad:
        screen, resolution = screen_from_design(args.h5ad, args.design, perturbation_col=args.perturbation_col, control_label=args.control_label,
                                                batch_col=args.batch_col, gene_symbol_col=args.gene_symbol_col)
        print("screen:", json.dumps(resolution, default=str))
    elif args.screen:
        try:
            screen = SingleScreen.load(args.screen)
        except KeyError:
            screen = PairScreen.load(args.screen)
    else:
        raise SystemExit("give either --design and --h5ad, or --screen")
    proposers = [load_proposer(s) for s in args.proposer]
    if not proposers and args.no_baselines:
        raise SystemExit("nothing to run: give --proposer or drop --no-baselines")
    kb = KnowledgeBase.load(args.kb) if args.kb else None
    settings = ReplaySettings.for_screen(screen, n_seed=args.n_seed, batch_size=args.batch_size, budget=args.budget)
    if (args.batch_size or args.n_seed) and not args.budget and settings.budget < 4 * settings.batch_size:
        settings.budget = 4 * settings.batch_size
    rep = evaluate(screen, proposers, baselines=[] if args.no_baselines else "default", seeds=args.seeds, kb=kb, settings=settings,
                   out_dir=args.output, workers=args.workers, untested_error=args.untested_error)
    if resolution:
        (Path(args.output) / "replay_screen.json").write_text(json.dumps(resolution, indent=2, default=str))
    print(rep.to_markdown())
    print(f"files written to {args.output}")
    return 0

"""Experiment proposer and its retrospective benchmark.

Kept separate from the curation code: nothing in the rest of Cassette imports this package except the
``cassette propose`` command registration. Names are imported lazily so ``cassette --help`` stays fast
(scikit-learn is only loaded when the proposer is used).
"""

from __future__ import annotations

import importlib

_EXPORTS = {
    "Campaign": "campaign", "Trace": "campaign", "View": "campaign", "run_campaign": "campaign",
    "PairScreen": "data", "load_norman": "data", "screen_from_adata": "data",
    "DEFINITIONS": "objectives", "hit_mask": "objectives", "objective_values": "objectives",
    "ModelStrategy": "strategies", "RandomStrategy": "strategies", "TopSinglesStrategy": "strategies",
    "default_strategies": "strategies", "variant_strategies": "strategies",
    "SingleScreen": "singles", "load_replogle": "singles", "GeneCampaign": "gene_campaign", "run_gene_campaign": "gene_campaign",
    "default_gene_strategies": "gene_strategies",
    "KnowledgeBase": "knowledge", "build_knowledge_base": "knowledge", "make_synthetic_knowledge": "knowledge",
    "knowledge_rules": "knowledge_strategies", "knowledge_models": "knowledge_strategies",
    "run_benchmark_knowledge": "knowledge_benchmark",
}
__all__ = sorted(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        return getattr(importlib.import_module(f".{_EXPORTS[name]}", __name__), name)
    raise AttributeError(name)

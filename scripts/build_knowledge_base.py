#!/usr/bin/env python3
"""Build the gene-level knowledge base from the files fetched by fetch_knowledge_sources.py.

    uv run python scripts/build_knowledge_base.py            # reads data/knowledge/<source>/, writes data/knowledge/kb.npz

Prints the circularity audit (annotations citing the Replogle 2022 paper, STRING evidence dropped, DepMap lines removed,
GenePT text mentioning K562 or Perturb-seq) and writes it to data/knowledge/audit.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cassette.propose.knowledge import build_knowledge_base

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, default=ROOT / "data/knowledge")
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args()
    kb = build_knowledge_base(a.root)
    out = a.out or a.root / "kb.npz"
    kb.save(out)
    (a.root / "audit.json").write_text(json.dumps(kb.meta["audit"], indent=2))
    print(f"wrote {out}: {kb.meta['n_genes']} genes, blocks {sorted(kb.blocks)}")
    print(json.dumps({k: v for k, v in kb.meta["audit"].items() if k != "depmap_removed_lines_clean"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

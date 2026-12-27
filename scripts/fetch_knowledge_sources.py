#!/usr/bin/env python3
"""Download the public prior-knowledge sources used by the knowledge benchmark (`cassette.propose.knowledge`).

Every source is free to download without an account and licensed for reuse; each entry below records the URL, the
version we used, the licence and the SHA-256 of the exact bytes (`--verify` re-checks them; upstream "current" files
change over time, so a mismatch means upstream was updated, not that the download is corrupt: the benchmark numbers
in results/propose/README.md refer to the checksummed files). Files go to data/knowledge/<source>/ (git-ignored).

    uv run python scripts/fetch_knowledge_sources.py            # everything (~1.1 GB)
    uv run python scripts/fetch_knowledge_sources.py --list
    uv run python scripts/fetch_knowledge_sources.py go string  # selected sources
    uv run python scripts/fetch_knowledge_sources.py --verify

Considered and skipped: CORUM (licence restricts commercial reuse; Complex Portal covers the same ground under CC0),
the DepMap portal download page (behind a bot check; the same release is on figshare), Geneformer / scGPT embeddings
(need a model run, trained on single-cell corpora that may contain this screen), and any source needing registration.
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

DEST = Path(__file__).resolve().parent.parent / "data" / "knowledge"
CHUNK = 1 << 20

# source -> dict(version, licence, citation, files=[(local name, url, sha256, approx bytes)])
SOURCES: dict[str, dict] = {
    "go": {
        "what": "Gene Ontology annotations of human proteins (GOA) and the ontology",
        "version": "GO release 2026-08-05; goa_human.gaf generated 2026-05-21 (GAF 2.2)",
        "licence": "CC BY 4.0 (https://geneontology.org/docs/go-citation-policy/)",
        "files": [
            ("goa_human.gaf.gz", "https://current.geneontology.org/annotations/goa_human.gaf.gz",
             "db472faff1785878521693af62646546cea6af4a386609dd01c72c0554a46a30", 15_041_996),
            ("go-basic.obo", "https://current.geneontology.org/ontology/go-basic.obo",
             "b08d45b268b8c24ccb2513dbbbc7d4df9f6521c099b413f79eb31e06e0fa3bcc", 32_227_785),
        ],
    },
    "complexportal": {
        "what": "Complex Portal: manually curated human protein complexes (EMBL-EBI)",
        "version": "release 2026-11-20 (complextab/9606.tsv)",
        "licence": "CC0 1.0 (https://www.ebi.ac.uk/complexportal/about)",
        "files": [
            ("9606.tsv", "https://ftp.ebi.ac.uk/pub/databases/intact/complex/2026-11-20/complextab/9606.tsv",
             "f9e977e0cce4f518de066eb267c70cabc2f8c1e659cfc1c164fbee41d4380d53", 5_362_905),
        ],
    },
    "string": {
        "what": "STRING protein-protein association network, human, per-channel scores",
        "version": "STRING v12.0 (July 2023)",
        "licence": "CC BY 4.0 (https://string-db.org/cgi/access)",
        "files": [
            ("9606.protein.links.detailed.v12.0.txt.gz",
             "https://stringdb-downloads.org/download/protein.links.detailed.v12.0/9606.protein.links.detailed.v12.0.txt.gz",
             "28a2ea3b22c964e691c0f2f934c5e3e397a4b0a12c833d8787fa02b7847b91b6", 139_634_808),
            ("9606.protein.info.v12.0.txt.gz",
             "https://stringdb-downloads.org/download/protein.info.v12.0/9606.protein.info.v12.0.txt.gz",
             "144de4b0d98c6a7dfde6ddc2591cf88657f27b989eadff4f501450c3ed1f0f1c", 1_970_090),
        ],
    },
    "reactome": {
        "what": "Reactome pathways (gene-symbol sets)",
        "version": "Reactome release 99 (ReactomePathways.gmt.zip downloaded 2026-12-24; contents dated 2026-12-11)",
        "licence": "CC0 1.0 (https://reactome.org/license)",
        "files": [
            ("ReactomePathways.gmt.zip", "https://reactome.org/download/current/ReactomePathways.gmt.zip",
             "417d34232f689fbfcd9c6f292eaf4acc6d4b3c94da1151652fbb33a4024f4c36", 303_347),
        ],
    },
    "depmap": {
        "what": "DepMap CRISPR gene effect (Chronos) across cancer cell lines, and the cell-line table",
        "version": "DepMap Public 24Q4 (figshare.plus DOI 10.25452/figshare.plus.27993248.v1, via the figshare mirror because "
                   "depmap.org downloads sit behind a bot check)",
        "licence": "CC BY 4.0 (figshare.plus record 27993248)",
        "files": [
            ("CRISPRGeneEffect.csv", "https://ndownloader.figshare.com/files/51064667",
             "3d8f3ec6dbf2db7ff834b79b508622ec0b226f3518003fe96ecf5a4fcf167e3b", 428_678_699),
            ("Model.csv", "https://ndownloader.figshare.com/files/51065297",
             "b7a0c1385e6cef30132b56aff61f1261d11e3f490490b355c430d32ee0dbdcfa", 645_696),
        ],
    },
    "genept": {
        "what": "GenePT gene embeddings (OpenAI text-embedding-ada-002 of NCBI gene summaries; plain pickle of numpy arrays, CPU only)",
        "version": "Zenodo record 10833191 (GenePT_emebdding_v2.zip, 2024-03-18)",
        "licence": "CC BY 4.0 (Zenodo record 10833191)",
        "files": [
            ("GenePT_emebdding_v2.zip", "https://zenodo.org/records/10833191/files/GenePT_emebdding_v2.zip?download=1",
             "6193575dcbd7bbf214c8ca3eb518cb3d13272443f98ecd6c26402411a7ca745e", 574_395_233),
        ],
    },
}


def sha256sum(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def fetch_file(dest_dir: Path, name: str, url: str, sha: str) -> None:
    target = dest_dir / name
    if target.exists() and sha256sum(target) == sha:
        print(f"[ok]   {target.relative_to(DEST.parent.parent)} verified")
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    print(f"[get]  {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "cassette-fetch/0.1"})
    with urllib.request.urlopen(req) as resp, part.open("wb") as out:
        for block in iter(lambda: resp.read(CHUNK), b""):
            out.write(block)
    got = sha256sum(part)
    if got != sha:
        part.unlink()
        raise SystemExit(f"[fail] {name}: sha256 {got} != pinned {sha}. Upstream may have been updated; the partial file was removed.")
    part.rename(target)
    print(f"[ok]   {name} sha256 {sha}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sources", nargs="*", help=f"default: all of {', '.join(SOURCES)}")
    p.add_argument("--dest", type=Path, default=DEST)
    p.add_argument("--list", action="store_true")
    p.add_argument("--verify", action="store_true", help="re-check checksums of files already on disk, download nothing")
    a = p.parse_args(argv)
    if a.list:
        for k, s in SOURCES.items():
            print(f"{k:14} {s['what']}\n{'':14} version: {s['version']}\n{'':14} licence: {s['licence']}")
            for name, url, sha, size in s["files"]:
                print(f"{'':14} {name} ({size / 1e6:.0f} MB) sha256:{sha}\n{'':14} {url}")
        return 0
    unknown = [s for s in a.sources if s not in SOURCES]
    if unknown:
        p.error(f"unknown source(s) {unknown}; choose from {list(SOURCES)}")
    bad = 0
    for key in a.sources or list(SOURCES):
        for name, url, sha, _ in SOURCES[key]["files"]:
            path = a.dest / key / name
            if a.verify:
                ok = path.exists() and sha256sum(path) == sha
                print(("[ok]   " if ok else "[BAD]  ") + str(path))
                bad += not ok
            else:
                fetch_file(a.dest / key, name, url, sha)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

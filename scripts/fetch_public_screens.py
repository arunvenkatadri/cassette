#!/usr/bin/env python3
"""Download the public perturbation screens used by the benchmarks and by scripts/run_real_data_checks.py.

Files come from the scPerturb harmonized collection on Zenodo
(record 13350497, "scPerturb Single-Cell Perturbation Data: RNA and protein
h5ad files", version 1.4; Peidli et al. 2024, Nature Methods). Each file is
checked against the MD5 published by Zenodo. Downloads resume if interrupted
and files that already verify are skipped.

    python scripts/fetch_public_screens.py            # all three, ~2.5 GB
    python scripts/fetch_public_screens.py norman2019  # just one
    python scripts/fetch_public_screens.py --list

Data goes to data/raw/ (git-ignored). Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

ZENODO_RECORD = "13350497"
BASE_URL = f"https://zenodo.org/records/{ZENODO_RECORD}/files"

# key -> (file name, md5, size in bytes (approx, for display), description)
SCREENS: dict[str, tuple[str, str, int, str]] = {
    "replogle2022_k562_essential": (
        "ReplogleWeissman2022_K562_essential.h5ad",
        "d8cba17576d1a8afc0f7d71b79cad0f7",
        1_546_000_000,
        "Replogle et al. 2022 Cell: K562 CRISPRi Perturb-seq, essential genes",
    ),
    "norman2019": (
        "NormanWeissman2019_filtered.h5ad",
        "c870e6967d91c017d9da827bab183cd6",
        698_000_000,
        "Norman et al. 2019 Science: K562 CRISPRa single and dual perturbations",
    ),
    "tian2021_crispri": (
        "TianKampmann2021_CRISPRi.h5ad",
        "70d260cf5587fc09d759b9f3e32785c6",
        289_000_000,
        "Tian et al. 2021 Nat Neurosci: CRISPRi CROP-seq in iPSC-derived neurons",
    ),
}

DEFAULT_DEST = Path(__file__).resolve().parent.parent / "data" / "raw"
CHUNK = 1 << 20


def md5sum(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def fetch(key: str, dest: Path) -> Path:
    fname, md5, size, desc = SCREENS[key]
    target = dest / fname
    if target.exists() and md5sum(target) == md5:
        print(f"[ok]   {fname} already present and verified")
        return target
    part = target.with_suffix(target.suffix + ".part")
    start = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(f"{BASE_URL}/{fname}?download=1", headers={"User-Agent": "cassette-fetch/0.1"})
    if start:
        req.add_header("Range", f"bytes={start}-")
    print(f"[get]  {fname} ({size / 1e9:.2f} GB) - {desc}" + (f", resuming at {start / 1e6:.0f} MB" if start else ""))
    with urllib.request.urlopen(req) as resp:
        mode = "ab" if start and resp.status == 206 else "wb"
        done = start if mode == "ab" else 0
        with part.open(mode) as out:
            for block in iter(lambda: resp.read(CHUNK), b""):
                out.write(block)
                done += len(block)
                if done % (100 * CHUNK) < CHUNK:
                    print(f"       {done / 1e6:8.0f} MB", file=sys.stderr)
    got = md5sum(part)
    if got != md5:
        part.unlink()
        raise SystemExit(f"[fail] {fname}: md5 {got} != expected {md5}; partial file removed, re-run to retry")
    part.rename(target)
    print(f"[ok]   {fname} md5 {md5}")
    return target


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("screens", nargs="*", help=f"which screens (default: all): {', '.join(SCREENS)}")
    p.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    p.add_argument("--list", action="store_true", help="list screens and exit")
    args = p.parse_args(argv)
    if args.list:
        for k, (fname, md5, size, desc) in SCREENS.items():
            print(f"{k:30} {size / 1e9:5.2f} GB  {fname}  md5:{md5}\n{'':30} {desc}")
        return 0
    unknown = [s for s in args.screens if s not in SCREENS]
    if unknown:
        p.error(f"unknown screen(s): {', '.join(unknown)}; choose from {', '.join(SCREENS)}")
    args.dest.mkdir(parents=True, exist_ok=True)
    for key in args.screens or list(SCREENS):
        fetch(key, args.dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

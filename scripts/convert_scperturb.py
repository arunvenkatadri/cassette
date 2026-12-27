#!/usr/bin/env python3
"""Turn scPerturb h5ad metadata into Cassette schema-v2 design files, recording where every field came from.

    python scripts/convert_scperturb.py                 # all screens in data/raw
    python scripts/convert_scperturb.py norman2019

For each screen this writes, under data/designs/ (git-ignored):

* ``<key>.csv``          one design row per (vector, target, element, GEM well, guide call), with ``n_cells``
* ``<key>.fields.json``  the provenance sidecar Cassette reads: for every schema field its status,
                         source and notes, plus what the schema still cannot express

Field status (Cassette's ``FieldStatus``):

* ``read``            copied from an obs column that means the same thing
* ``inferred``        derived from an obs column whose meaning had to be interpreted
* ``curated``         not in the file; taken from the paper or another primary source
* ``guessed``         not in the file and not confirmed from a primary source
* ``missing``         not available; left blank
* ``not_applicable``  does not apply to this screen (e.g. dose for a genetic screen)

Fetch the data first with scripts/fetch_public_screens.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import anndata as ad
import pandas as pd

from cassette.schema import FIELDS, SCHEMA_VERSION

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "designs"


@dataclass
class Field:
    status: str  # read | inferred | curated | guessed | missing | not_applicable
    source: str = ""
    note: str = ""
    # how to fill it: an obs column name, a constant, or a function of obs
    column: str | None = None
    value: Any = None
    fn: Callable[[pd.DataFrame], pd.Series] | None = None


def _norman_targets(obs: pd.DataFrame) -> pd.Series:
    """'SET_KLF1' -> 'KLF1;SET': a v2 targets list, genes sorted so A_B and B_A are one perturbation."""
    def fix(label: str) -> str:
        return label if label == "control" else ";".join(sorted(label.split("_")))
    return obs["perturbation"].astype(str).map(fix)


def _norman_guides(obs: pd.DataFrame) -> pd.Series:
    """'CELF2_NegCtrl0;CELF2_NegCtrl0' -> 'CELF2;NegCtrl0': the two guides of the vector (first copy of the pair)."""
    return obs["guide_id"].astype(str).str.split(";").str[0].str.split("_").str.join(";")


def _norman_guide_call(obs: pd.DataFrame) -> pd.Series:
    """good_coverage False -> low_confidence; number_of_cells (cells in the droplet) >= 2 -> multiplet; 1 -> single."""
    n = obs["number_of_cells"].astype(int)
    call = n.map(lambda v: "multiplet" if v >= 2 else "single")
    return call.where(obs["good_coverage"].astype(bool), "low_confidence")


def _control_from_guides(obs: pd.DataFrame, prefix: str) -> pd.Series:
    """'non_targeting' for control cells whose guide names start with the non-targeting prefix, else blank."""
    ctrl = obs["perturbation"].astype(str) == "control"
    nt = obs["guide_id"].astype(str).str.startswith(prefix)
    return pd.Series("", index=obs.index).where(~(ctrl & nt), "non_targeting")


def _replogle_gem_well(obs: pd.DataFrame) -> pd.Series:
    suffix = obs.index.str.rsplit("-", n=1).str[1].astype(int)
    if not (suffix == obs["batch"].to_numpy()).all():
        raise SystemExit("replogle: obs.batch no longer equals the barcode's gem-group suffix; re-check the gem_well mapping")
    return "gem" + obs["batch"].astype(str)


NA_GENETIC = {
    "dose": Field("not_applicable", note="genetic screen"),
    "dose_unit": Field("not_applicable", note="genetic screen"),
    "plate": Field("not_applicable", note="pooled screen, no plates"),
    "well": Field("not_applicable", note="pooled screen, no wells"),
}
NO_CONFIDENCE = Field("missing", note="no per-cell assignment confidence in the file")

SPECS: dict[str, dict[str, Any]] = {
    "replogle2022_k562_essential": {
        "file": "ReplogleWeissman2022_K562_essential.h5ad",
        "batch": "gem_well",
        "extras": ["gene_id", "sex", "age"],
        "fields": {
            "guide_id": Field("read", "obs.guide_id", column="guide_id",
                              note="The dual-sgRNA vector: both protospacers, 'A|B'."),
            "guides": Field("inferred", "obs.guide_id split on '|'",
                            fn=lambda o: o["guide_id"].astype(str).str.replace("|", ";", regex=False),
                            note="Every value holds exactly two sgRNAs (Replogle's dual-guide vector)."),
            "targets": Field("read", "obs.gene", column="gene",
                             note="obs also has 'perturbation' (controls 'control' there, 'non-targeting' in gene)."),
            "target_element": Field("read", "obs.transcript",
                                    fn=lambda o: o["transcript"].astype(str).replace("non-targeting", ""),
                                    note="P1 / P2 / P1P2 TSS, or an Ensembl transcript; blank for controls. "
                                         "118 genes are targeted at more than one element."),
            "perturbation_type": Field("curated", "paper (Replogle et al. 2022, Cell): CRISPRi", value="crispri",
                                       note="obs.perturbation_type is the generic 'CRISPR'."),
            "control_type": Field("inferred", "target label 'non-targeting'",
                                  note="Filled by Cassette from the control label; blank (n/a) for targeting rows."),
            "moi": Field("curated", "paper: low-MOI transduction (earlier curation note; no number given)", value="low",
                         note="Qualitative: the paper gives no number."),
            "timepoint": Field("guessed", "secondary sources (pertpy docs) disagree: day 6 or day 7", value="6d",
                               note="Not in the file. Methods not checked against the primary paper."),
            "cell_line": Field("read", "obs.cell_line", column="cell_line"),
            "cell_type": Field("not_applicable", note="undifferentiated cell line; cell type is the line itself"),
            "donor_id": Field("not_applicable", note="cell line; obs has donor sex/age (Female, 53) kept as extras"),
            "replicate": Field("missing", note="No replicate column; the 48 GEM wells are lanes of one pooled experiment."),
            "pool_id": Field("missing", note="Library name not in the file."),
            "gem_well": Field("inferred", "obs.batch", fn=_replogle_gem_well,
                              note="obs.batch equals the gem-group suffix of every cell barcode (checked on conversion)."),
            "sequencing_run_id": Field("missing", note="Not in the file (the GEM well is no longer stood in for it)."),
            "protocol": Field("curated", "paper", value="10x 3' v3 Perturb-seq, sgRNA direct capture"),
            "guide_assignment": Field("missing", note="The file holds only cells the authors assigned; no per-cell call "
                                                      "or multiplet flag is kept."),
            "n_guides_detected": Field("missing", note="nperts counts targets, not guides detected"),
            "guide_confidence": NO_CONFIDENCE,
            **NA_GENETIC,
        },
        "not_expressible": [
            "Per-cell normalisation covariates (z_gemgroup_UMI, core_scale_factor) are expression QC, not design; kept in the h5ad only.",
            "Cell-line donor attributes (sex, age) have no schema field for cell lines; kept as extra columns.",
            "Per-guide on-target knockdown efficiency (reported in the paper) has no field.",
            "The CRISPRi effector (dCas9-KRAB vs. dCas9-KRAB-MeCP2) can only be written into free-text protocol.",
        ],
    },
    "norman2019": {
        "file": "NormanWeissman2019_filtered.h5ad",
        "batch": "gem_well",
        "extras": [],
        "fields": {
            "guide_id": Field("read", "obs.guide_id", column="guide_id",
                              note="Guide-pair identity repeated twice ('A_B;A_B'); in 630 cells the second copy has "
                                   "an undocumented '_1'/'_2' suffix. Kept verbatim."),
            "guides": Field("inferred", "obs.guide_id: first copy, split on '_'", fn=_norman_guides,
                            note="Two guides per vector; a NegCtrl guide fills the second slot of single perturbations."),
            "targets": Field("inferred", "obs.perturbation split on '_'", fn=_norman_targets,
                             note="Dual perturbations are 'A_B'; written as the list 'A;B' with genes sorted so A_B and "
                                  "B_A are one perturbation."),
            "target_element": Field("missing", note="CRISPRa guides target promoters; which TSS is not in the file."),
            "perturbation_type": Field("curated", "paper (Norman et al. 2019, Science): CRISPRa (SunTag)", value="crispra",
                                       note="obs.perturbation_type is the generic 'CRISPR'."),
            "control_type": Field("inferred", "guide names NegCtrlN", fn=lambda o: _control_from_guides(o, "NegCtrl"),
                                  note="Control cells carry two NegCtrl guides; the label itself is just 'control'."),
            "moi": Field("missing", note="Not in the file. Dual perturbations come from one two-guide vector "
                                         "(now expressed with guides), not from high MOI; no MOI source checked."),
            "timepoint": Field("missing", note="Not in the file; not found in the sources checked."),
            "cell_line": Field("read", "obs.cell_line", column="cell_line"),
            "cell_type": Field("read", "obs.celltype", column="celltype", note="scPerturb annotation: 'lymphoblasts'."),
            "donor_id": Field("not_applicable", note="cell line"),
            "replicate": Field("missing", note="No replicate column; the 8 gem groups are 10x lanes."),
            "pool_id": Field("missing"),
            "gem_well": Field("read", "obs.gemgroup", fn=lambda o: "gem" + o["gemgroup"].astype(str)),
            "sequencing_run_id": Field("missing", note="Not in the file."),
            "protocol": Field("guessed", "recollection of the paper, not re-checked", value="10x 3' v2 Perturb-seq, guide barcode"),
            "guide_assignment": Field("inferred", "obs.good_coverage and obs.number_of_cells", fn=_norman_guide_call,
                                      note="good_coverage False -> low_confidence (exactly the number_of_cells = 0 cells); "
                                           "number_of_cells >= 2 (cells in the droplet) -> multiplet; 1 -> single."),
            "n_guides_detected": Field("missing", note="number_of_cells counts cells per droplet, not guides"),
            "guide_confidence": Field("missing", note="obs.coverage is a UMI coverage, not a 0-1 confidence"),
            **NA_GENETIC,
        },
        "not_expressible": [
            "The meaning of the '_1'/'_2' suffix on the second guide-pair copy (630 cells) is undocumented.",
            "obs.coverage (guide UMI coverage) is a confidence proxy on another scale; guide_confidence takes 0-1 only.",
            "Which vector slot each guide occupies is implied only by list order, not stated.",
        ],
    },
    "tian2021_crispri": {
        "file": "TianKampmann2021_CRISPRi.h5ad",
        "batch": "gem_well",
        "extras": [],
        "fields": {
            "guide_id": Field("read", "obs.guide_id", column="guide_id"),
            "guides": Field("curated", "CROP-seq method: one sgRNA per vector", column="guide_id"),
            "targets": Field("read", "obs.perturbation", column="perturbation",
                             note="Controls are 'control' here but their guides are named 'non-targeting_NNNNN_i1'."),
            "target_element": Field("missing", note="CRISPRi TSS choice not in the file ('_iN' is a guide index)."),
            "perturbation_type": Field("curated", "dataset name (TianKampmann2021_CRISPRi)", value="crispri",
                                       note="obs.perturbation_type is the generic 'CRISPR'."),
            "control_type": Field("inferred", "guide names 'non-targeting_*'",
                                  fn=lambda o: _control_from_guides(o, "non-targeting")),
            "moi": Field("curated", "CROP-seq platform paper (Tian et al. 2019): low MOI, no number (earlier curation note)",
                         value="low"),
            "timepoint": Field("missing", note="Days of neuronal differentiation at harvest not in the file; "
                                               "not confirmed from the 2021 paper."),
            "cell_line": Field("curated", "paper: CRISPRi i3N line derived from WTC11 iPSCs", value="WTC11"),
            "cell_type": Field("read", "obs.celltype", column="celltype", note="'iPSC-induced neuron'"),
            "donor_id": Field("not_applicable", note="single iPSC line (one donor)"),
            "replicate": Field("missing", note="obs.batch (1-4) might be replicates or 10x lanes; scPerturb does not say."),
            "pool_id": Field("missing"),
            "gem_well": Field("guessed", "obs.batch", fn=lambda o: "batch" + o["batch"].astype(str),
                              note="Meaning of 'batch' undocumented; every batch has all 185 labels, consistent with "
                                   "lanes of one pooled experiment, but they could be replicates."),
            "sequencing_run_id": Field("missing", note="Not in the file."),
            "protocol": Field("curated", "paper", value="10x 3' CROP-seq"),
            "guide_assignment": Field("missing", note="The file holds only assigned cells; no call or multiplet flag."),
            "n_guides_detected": Field("missing"),
            "guide_confidence": NO_CONFIDENCE,
            **NA_GENETIC,
        },
        "not_expressible": [
            "Time since differentiation and time since perturbation are different clocks; the schema has one timepoint "
            "(hours after perturbation).",
            "Whether obs.batch is a lane or a replicate is unknown, so it is recorded as a guessed gem_well.",
            "The CRISPRi effector (dCas9-KRAB in i3N cells) can only be written into free-text protocol.",
        ],
    },
}

def _fill(obs: pd.DataFrame, f: Field) -> pd.Series | Any:
    if f.fn is not None:
        return f.fn(obs)
    if f.column is not None:
        return obs[f.column].astype(str)
    return f.value


def convert(key: str, raw_dir: Path = RAW, out_dir: Path = OUT) -> tuple[Path, Path]:
    spec = SPECS[key]
    assert set(spec["fields"]) == set(FIELDS), set(FIELDS) ^ set(spec["fields"])
    path = raw_dir / spec["file"]
    obs = ad.read_h5ad(path, backed="r").obs.copy()
    frame = pd.DataFrame(index=obs.index)
    for name in FIELDS:
        f = spec["fields"][name]
        if f.status in ("missing", "not_applicable") or (f.fn is None and f.column is None and f.value is None):
            continue
        v = _fill(obs, f)
        frame[name] = v.to_numpy() if isinstance(v, pd.Series) else v
    for extra in spec["extras"]:
        frame[extra] = obs[extra].astype(str).to_numpy()
    keys = list(frame.columns)
    design = frame.groupby(keys, observed=True, sort=True, dropna=False).size().rename("n_cells").reset_index()
    design.insert(0, "schema_version", SCHEMA_VERSION)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv = out_dir / f"{key}.csv"
    design.to_csv(csv, index=False)
    fields = {name: {k: getattr(spec["fields"][name], k) for k in ("status", "source", "note")} for name in FIELDS}
    meta = {
        "schema_version": SCHEMA_VERSION,
        "key": key,
        "source_file": spec["file"],
        "n_cells": int(len(obs)),
        "n_design_rows": int(len(design)),
        "row_unit": "one row per (vector, targets, element, GEM well, guide call), with n_cells",
        "fields": fields,
        "not_expressible": spec["not_expressible"],
    }
    js = out_dir / f"{key}.fields.json"
    js.write_text(json.dumps(meta, indent=2))
    return csv, js


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("screens", nargs="*", help=f"default: all of {', '.join(SPECS)}")
    args = p.parse_args(argv)
    for key in args.screens or list(SPECS):
        if key not in SPECS:
            p.error(f"unknown screen {key!r}")
        if not (RAW / SPECS[key]["file"]).exists():
            print(f"skip {key}: {SPECS[key]['file']} not in {RAW}; run scripts/fetch_public_screens.py", file=sys.stderr)
            continue
        csv, js = convert(key)
        print(f"{key}: wrote {csv.relative_to(ROOT)} and {js.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

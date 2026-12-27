#!/usr/bin/env python3
"""Run Cassette on three public screens and report what the schema can and cannot express.

    python scripts/fetch_public_screens.py
    python scripts/convert_scperturb.py
    python scripts/run_real_data_checks.py      # writes data/results/summary.json and prints it

Runs the validator on each converted design, compare_screens on the designs and
on the raw h5ad files, perturbation hold-outs on each screen, and a cell-line
hold-out on the three designs pooled together (per-row provenance columns keep
each screen's field statuses through the pooling).

Field provenance is counted from the validator's own report (schema v2,
``field_provenance``): for each field, its dominant status. ``BASELINE_V1``
holds the statuses the schema-v1 conversion recorded (commit e3a2849), so the
script prints before/after numbers.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pandas as pd

from cassette.compare import compare_screens
from cassette.io import load_screen
from cassette.schema import target_components
from cassette.splits import make_splits, split_frame
from cassette.validate import validate_design

ROOT = Path(__file__).resolve().parent.parent
DESIGNS = ROOT / "data" / "designs"
RAW = ROOT / "data" / "raw"
RESULTS = ROOT / "data" / "results"
SCREENS = {
    "replogle2022_k562_essential": "ReplogleWeissman2022_K562_essential.h5ad",
    "norman2019": "NormanWeissman2019_filtered.h5ad",
    "tian2021_crispri": "TianKampmann2021_CRISPRi.h5ad",
}
# Required fields plus the ones the validator says models need for a genetic screen (same set as the v1 report).
SCORED = ("guide_id", "targets", "perturbation_type", "cell_line", "timepoint", "replicate", "sequencing_run_id", "moi")
STATUSES = ("read", "inferred", "curated", "guessed", "missing", "not_applicable")

# Statuses recorded by the schema-v1 converter (commit e3a2849; 'auto' = read, 'n/a' = not_applicable).
# v1 had 15 fields; it could not represent guides, target_element, control_type, cell_type, gem_well,
# guide_assignment, n_guides_detected or guide_confidence at all.
BASELINE_V1 = {
    "replogle2022_k562_essential": {
        "guide_id": "read", "targets": "read", "perturbation_type": "curated", "cell_line": "read",
        "timepoint": "guessed", "replicate": "missing", "sequencing_run_id": "inferred", "moi": "missing",
        "protocol": "curated", "pool_id": "missing", "donor_id": "not_applicable", "plate": "not_applicable",
        "well": "not_applicable", "dose": "not_applicable", "dose_unit": "not_applicable"},
    "norman2019": {
        "guide_id": "read", "targets": "inferred", "perturbation_type": "curated", "cell_line": "read",
        "timepoint": "missing", "replicate": "missing", "sequencing_run_id": "inferred", "moi": "missing",
        "protocol": "guessed", "pool_id": "missing", "donor_id": "not_applicable", "plate": "not_applicable",
        "well": "not_applicable", "dose": "not_applicable", "dose_unit": "not_applicable"},
    "tian2021_crispri": {
        "guide_id": "read", "targets": "read", "perturbation_type": "curated", "cell_line": "curated",
        "timepoint": "missing", "replicate": "missing", "sequencing_run_id": "inferred", "moi": "missing",
        "protocol": "curated", "pool_id": "missing", "donor_id": "not_applicable", "plate": "not_applicable",
        "well": "not_applicable", "dose": "not_applicable", "dose_unit": "not_applicable"},
}


def tally(statuses: dict[str, str], fields=None) -> dict[str, int]:
    c = Counter(statuses[f] for f in (fields or statuses))
    return {s: c.get(s, 0) for s in STATUSES}


def field_scores(key: str, report) -> dict:
    after = {f: p["status"] for f, p in report.field_provenance.items()}
    before = BASELINE_V1[key]
    return {
        "statuses": after,
        "scored_8": {"before_v1": tally(before, SCORED), "after_v2": tally(after, SCORED)},
        "all_fields": {"before_v1": {"n_fields": len(before), **tally(before)},
                       "after_v2": {"n_fields": len(after), **tally(after)}},
        "changed": {f: [before.get(f, "not expressible"), after[f]] for f in after if before.get(f) != after[f]},
    }


def with_row_provenance(design: pd.DataFrame, fields_json: dict) -> pd.DataFrame:
    """Copy the sidecar's column-level statuses into per-row <field>_provenance columns (for pooling)."""
    out = design.copy()
    for field, entry in fields_json["fields"].items():
        if entry["status"] != "read":
            out[f"{field}_provenance"] = entry["status"]
    return out


def leaky_label_combos(obs: pd.DataFrame, seeds: range) -> list[int]:
    out = []
    for seed in seeds:
        r = split_frame(obs, "perturbation", 0.2, 0.1, seed=seed, combos="label")
        labels = obs["target_gene"].astype(str)
        train = {g for lab, sp in zip(labels, r.assignments) if sp == "train" for g in target_components(lab)}
        held = {lab for lab, sp in zip(labels, r.assignments) if sp in ("val", "test")}
        out.append(sum(1 for lab in held if len(target_components(lab)) > 1 and set(target_components(lab)) <= train))
    return out


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    out: dict = {"screens": {}}
    for key in SCREENS:
        meta = json.loads((DESIGNS / f"{key}.fields.json").read_text())
        report = validate_design(DESIGNS / f"{key}.csv")
        split = make_splits(DESIGNS / f"{key}.csv", "perturbation", test_fraction=0.2, val_fraction=0.1)
        out["screens"][key] = {
            "n_cells": meta["n_cells"],
            "n_design_rows": meta["n_design_rows"],
            "schema_version": report.schema_version,
            "fields": field_scores(key, report),
            "not_expressible": meta.get("not_expressible", []),
            "validate": {"ok": report.ok, "errors": len(report.errors), "warnings": len(report.warnings),
                         "warning_messages": [str(w) for w in report.warnings],
                         "missing_model_metadata": report.missing_model_metadata},
            "split_perturbation": {k: v for k, v in split.summary().items() if k != "groups"},
        }
    norman = load_screen(DESIGNS / "norman2019.csv")
    out["norman_label_split_fully_seen_combos_seeds0_9"] = leaky_label_combos(norman.obs, range(10))

    names = ["replogle", "norman", "tian"]
    out["compare_designs"] = compare_screens([DESIGNS / f"{k}.csv" for k in SCREENS], names=names).to_dict()
    out["compare_raw_h5ad"] = compare_screens([RAW / f for f in SCREENS.values()], names=names).to_dict()

    frames = []
    for key in SCREENS:
        d = pd.read_csv(DESIGNS / f"{key}.csv", dtype=str, keep_default_na=False)
        d = with_row_provenance(d, json.loads((DESIGNS / f"{key}.fields.json").read_text()))
        d["screen"] = key
        frames.append(d)
    pooled_path = DESIGNS / "pooled_three_screens.csv"
    pd.concat(frames, ignore_index=True).fillna("").to_csv(pooled_path, index=False)
    pooled = validate_design(pooled_path)
    out["pooled"] = {"rows": pooled.n_rows, "ok": pooled.ok, "warnings": [str(w) for w in pooled.warnings],
                     "field_provenance": pooled.field_provenance}
    cl = make_splits(pooled_path, "cell_line", test_fraction=0.34)
    out["split_cell_line_pooled"] = cl.summary()

    path = RESULTS / "summary.json"
    path.write_text(json.dumps(out, indent=2, default=str))
    head = "".join(f"{st[:8]:>9}" for st in STATUSES)
    for key, s in out["screens"].items():
        f = s["fields"]
        print(f"\n{key}: schema v{s['schema_version']}, validate ok={s['validate']['ok']} "
              f"warnings={s['validate']['warnings']}")
        print(f"  {'':24}{head}")
        for label, block, sub in (("8 scored fields, v1", "scored_8", "before_v1"), ("8 scored fields, v2", "scored_8", "after_v2"),
                                  ("all fields, v1", "all_fields", "before_v1"), ("all fields, v2", "all_fields", "after_v2")):
            row = f[block][sub]
            n = row.get("n_fields", len(SCORED))
            print(f"  {label + f' ({n})':24}" + "".join(f"{row[st]:>9}" for st in STATUSES))
        for field, (b, a) in f["changed"].items():
            print(f"    {field}: {b} -> {a}")
        for line in s["not_expressible"]:
            print(f"  still not expressible: {line}")
    print("Norman by-label split, held-out combos with both genes in train:", out["norman_label_split_fully_seen_combos_seeds0_9"])
    print("\n".join("- " + line for line in out["compare_designs"]["summary"]))
    print("cell-line split warnings:", *out["split_cell_line_pooled"]["warnings"], sep="\n  ")
    print("pooled design provenance (dominant status per field):",
          {k: v["status"] for k, v in out["pooled"]["field_provenance"].items() if v["status"] != "read"})
    print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

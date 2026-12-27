"""Comparability notes across two or more screens.

For each experimental variable we collect the set of values each screen
records and classify it as shared, partly overlapping, different, or not
recorded, then explain what that means for combining the screens. Each
variable also carries its per-screen provenance (read from the file, inferred,
curated from the paper, guessed, missing), and a note says so when a compared
value is a guess.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from .io import Screen, load_screen
from .schema import AMBIGUOUS_PERTURBATION_LABELS, normalise_perturbation_type, perturbation_key, target_components

Status = Literal["shared", "overlapping", "different", "not_recorded"]

# variable -> (label, what a difference means for combining screens)
VARIABLES: dict[str, tuple[str, str]] = {
    "cell_line": ("cell line", "perturbation effects are context-specific and often do not transfer between lines"),
    "donor_id": ("donor", "donor genetics shift baseline expression; treat donor as a batch or hold it out"),
    "perturbation_type": (
        "perturbation type",
        "knockout and CRISPRi lower target expression while CRISPRa raises it, so effects can have opposite "
        "sign, not just different size; knockout and CRISPRi also differ in penetrance",
    ),
    "moi": ("MOI", "higher MOI means more multiply-infected cells and diluted single-guide effects"),
    "dose": ("dose", "compound effects depend on dose; compare only at matched doses"),
    "timepoint": ("timepoint", "responses grow, decay or change sign over time; compare matched timepoints"),
    "protocol": ("protocol", "assay chemistry changes capture efficiency and gene detection; expect batch effects"),
    "pool_id": ("guide pool/library", "different libraries target different guides with different efficiencies"),
    "cell_type": (
        "cell type / differentiation state",
        "the same parent line in another cell type or differentiation state expresses different genes, "
        "so perturbation effects need not transfer",
    ),
    "control_type": (
        "control type",
        "safe-targeting controls cut DNA and trigger a damage response that non-targeting controls do not, "
        "so the baselines differ and every effect estimate shifts (most for knockout)",
    ),
    "guides_per_vector": (
        "guides per vector",
        "dual-guide vectors usually knock down more strongly than single guides, so effect sizes are not directly comparable",
    ),
}
# Variables compared only when at least one screen records them (schema v2 additions).
OPTIONAL_VARIABLES = {"cell_type", "control_type", "guides_per_vector"}
# Variable -> schema field whose provenance applies.
PROVENANCE_OF = {"guides_per_vector": "guides"}


@dataclass
class VariableComparison:
    variable: str
    label: str
    status: Status
    values: dict[str, list[Any] | None]
    note: str
    provenance: dict[str, str | None] = field(default_factory=dict)  # screen -> status of the compared values
    guessed: list[str] = field(default_factory=list)  # screens whose compared value is a guess

    def to_dict(self) -> dict[str, Any]:
        return {
            "variable": self.variable,
            "status": self.status,
            "values": self.values,
            "provenance": self.provenance,
            "guessed_for": self.guessed,
            "note": self.note,
        }


@dataclass
class ComparisonReport:
    screens: list[dict[str, Any]]
    variables: list[VariableComparison]
    perturbation_overlap: dict[str, Any]
    summary: list[str] = field(default_factory=list)
    measured_genes: dict[str, Any] | None = None
    guide_qc: dict[str, Any] = field(default_factory=dict)

    def by_status(self, status: Status) -> list[str]:
        return [v.variable for v in self.variables if v.status == status]

    def to_dict(self) -> dict[str, Any]:
        return {
            "screens": self.screens,
            "shared": self.by_status("shared"),
            "differ": self.by_status("different") + self.by_status("overlapping"),
            "not_recorded": self.by_status("not_recorded"),
            "variables": [v.to_dict() for v in self.variables],
            "perturbation_overlap": self.perturbation_overlap,
            "measured_genes": self.measured_genes,
            "guide_qc": self.guide_qc,
            "guessed": {v.variable: v.guessed for v in self.variables if v.guessed},
            "summary": self.summary,
        }

    def to_text(self) -> str:
        head = ", ".join(f"{s['name']} ({s['n_rows']} {s['unit']})" for s in self.screens)
        return "\n".join([f"Comparing {head}", "", *(f"- {line}" for line in self.summary)])


def _fmt(variable: str, value: Any) -> str:
    if variable == "timepoint" and isinstance(value, (int, float)):
        return f"{value / 24:g} d" if value >= 24 and value % 24 == 0 else f"{value:g} h"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _guides_per_vector(obs: pd.DataFrame) -> pd.Series | None:
    if "n_guides" in obs.columns:
        return pd.to_numeric(obs["n_guides"], errors="coerce")
    if "guides" in obs.columns:
        return obs["guides"].map(lambda v: len([g for g in str(v).replace("|", ";").split(";") if g.strip()])
                                 if pd.notna(v) and str(v).strip() else None)
    return None


def _values(obs: pd.DataFrame, variable: str) -> list[Any] | None:
    if variable == "guides_per_vector":
        n = _guides_per_vector(obs)
        if n is None:
            return None
        n = n.dropna()
        return sorted({int(v) for v in n}) or None
    if variable not in obs.columns:
        return None
    col = obs[variable].dropna()
    if variable == "perturbation_type":  # controls are not a modality difference
        col = col.map(lambda v: normalise_perturbation_type(v) or str(v))
        col = col[col != "control"]
    col = col[col.astype(str).str.strip() != ""]
    if col.empty:
        return None
    if variable == "dose" and "dose_unit" in obs.columns:
        sub = obs.loc[col.index]
        vals = {f"{_fmt('dose', d)} {u}" for d, u in zip(sub["dose"], sub["dose_unit"]) if pd.notna(d)}
        return sorted(vals)
    uniq = pd.unique(col.to_numpy())
    try:
        return sorted(v.item() if hasattr(v, "item") else v for v in uniq)
    except TypeError:
        return sorted(map(str, uniq))


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _cap(text: str) -> str:
    return text[0].upper() + text[1:]


def _grouped(fmt: dict[str, list[str] | None]) -> str:
    """'a and b use K562; c uses WTC11': screens with identical values are named together."""
    groups: dict[tuple[str, ...], list[str]] = {}
    for screen, vals in fmt.items():
        groups.setdefault(tuple(vals or ()), []).append(screen)
    parts = []
    for vals, names in groups.items():
        verb = "use" if len(names) > 1 else "uses"
        parts.append(f"{_join(names)} {verb} {_join(list(vals))}")
    return "; ".join(parts)


def _describe(variable: str, label: str, status: Status, values: dict[str, list[Any] | None]) -> str:
    meaning = VARIABLES[variable][1]
    fmt = {s: ([_fmt(variable, v) for v in vs] if vs is not None else None) for s, vs in values.items()}
    if status == "not_recorded":
        missing = [s for s, v in fmt.items() if v is None]
        if len(missing) == len(fmt):
            return f"{_cap(label)} is not recorded in any screen, so it cannot be checked ({meaning})."
        return f"{_cap(label)} is not recorded for {_join(missing)}, so it cannot be checked against the others. Record it before pooling."
    if status == "shared":
        only = next(iter(fmt.values()))
        return f"All screens share the same {label}: {_join(only)}."
    per = _grouped(fmt)
    if status == "overlapping":
        common = set.intersection(*(set(v) for v in fmt.values()))
        return f"{_cap(label)} partly overlaps ({_join(sorted(common))} in common): {per}. Restrict to the shared values to compare like with like; {meaning}."
    return f"{_cap(label)} differs: {per}. {_cap(meaning)}."


def _provenance(screen: Screen, variable: str) -> tuple[str | None, bool, str]:
    """(dominant status, any guessed value, source) of the field behind a compared variable."""
    entry = screen.provenance.get(PROVENANCE_OF.get(variable, variable))
    if not entry:
        return None, False, ""
    guessed = entry.get("status") == "guessed" or bool(entry.get("counts", {}).get("guessed"))
    return entry.get("status"), guessed, entry.get("source") or ""


def _guess_note(label: str, guessed: dict[str, str]) -> str:
    parts = [f"{name} ({src})" if src else name for name, src in guessed.items()]
    return (
        f" Caution: the {label} for {_join(parts)} is a guess, not read from the data or confirmed from a "
        "primary source, so this comparison is unverified."
    )


def _compare_variable(screens: list[Screen], variable: str) -> VariableComparison:
    # A screen whose curator marked the field not applicable (e.g. cell type of an undifferentiated
    # line) is not "missing" it; compare the others and say so.
    na = [s for s in screens if _values(s.obs, variable) is None
          and _provenance(s, variable)[0] == "not_applicable"]
    rest = [s for s in screens if s not in na]
    if len(rest) < 2:
        na, rest = [], screens
    comp = _compare_values(rest, variable)
    if na:
        comp.values.update({s.name: None for s in na})
        notes = [f"{s.name} ({s.provenance[PROVENANCE_OF.get(variable, variable)].get('note')})"
                 if s.provenance[PROVENANCE_OF.get(variable, variable)].get("note") else s.name for s in na]
        comp.note += f" Not applicable to {_join(notes)}."
    guessed: dict[str, str] = {}
    for s in screens:
        status, is_guess, source = _provenance(s, variable)
        comp.provenance[s.name] = status
        if is_guess and comp.values.get(s.name) is not None:
            guessed[s.name] = source
    if guessed:
        comp.guessed = list(guessed)
        comp.note += _guess_note(comp.label, guessed)
    if variable == "moi" and any(isinstance(v, str) for vs in comp.values.values() if vs for v in vs):
        comp.note += (
            " Some MOI values are qualitative ('low'/'high'): the source gave no number, so they cannot be "
            "matched to a numeric MOI exactly."
        )
    return comp


def _compare_values(screens: list[Screen], variable: str) -> VariableComparison:
    label = VARIABLES[variable][0]
    values = {s.name: _values(s.obs, variable) for s in screens}
    present = [v for v in values.values() if v is not None]
    if variable == "perturbation_type":
        vague = [s for s, v in values.items() if v and any(perturbation_key(x) in AMBIGUOUS_PERTURBATION_LABELS for x in v)]
        if vague:
            note = (
                f"Perturbation type is ambiguous for {_join(vague)}: generic 'CRISPR' could mean knockout, "
                "CRISPRi or CRISPRa, which produce different effect sizes. Record the modality before pooling."
            )
            return VariableComparison(variable, label, "not_recorded", values, note)
    if len(present) < len(values):
        status: Status = "not_recorded"
    else:
        sets = [set(map(str, v)) for v in present]
        if all(s == sets[0] for s in sets):
            status = "shared"
        elif set.intersection(*sets):
            status = "overlapping"
        else:
            status = "different"
    return VariableComparison(variable, label, status, values, _describe(variable, label, status, values))


def _modalities(screens: list[Screen]) -> set[str]:
    out: set[str] = set()
    for s in screens:
        if "perturbation_type" in s.obs.columns:
            out |= set(s.obs["perturbation_type"].dropna().astype(str).str.lower())
    return out


def _relevant(screens: list[Screen], variable: str) -> bool:
    """Skip MOI for all-compound screens and dose for all-genetic screens."""
    recorded = any(_values(s.obs, variable) is not None for s in screens)
    if recorded:
        return True
    if variable in OPTIONAL_VARIABLES:
        return False
    if variable == "donor_id" and all(_values(s.obs, "cell_line") is not None for s in screens):
        return False  # cell-line screens: one donor per line, nothing to compare
    modalities = _modalities(screens) - {"control"}
    if not modalities:
        return True
    if variable == "dose":
        return "compound" in modalities
    if variable == "moi":
        return bool(modalities - {"compound"})
    return True


def _targets(screen: Screen) -> set[str]:
    obs = screen.obs
    if "target_gene" not in obs.columns:
        return set()
    mask = ~obs["is_control"] if "is_control" in obs.columns else slice(None)
    labels = obs.loc[mask, "target_gene"].dropna().astype(str).unique()
    return {g for t in labels for g in target_components(t)}


def _n_combinations(screen: Screen) -> int:
    obs = screen.obs
    if "target_gene" not in obs.columns:
        return 0
    mask = ~obs["is_control"] if "is_control" in obs.columns else slice(None)
    labels = obs.loc[mask, "target_gene"].dropna().astype(str).unique()
    return sum(1 for t in labels if len(target_components(t)) > 1)


def _guide_qc(screen: Screen) -> dict[str, Any] | None:
    """Fractions of cells per guide-assignment outcome, weighted by ``n_cells`` when design rows aggregate cells."""
    obs = screen.obs
    if "guide_assignment" not in obs.columns:
        return None
    calls = obs["guide_assignment"].astype(object).where(obs["guide_assignment"].notna(), None)
    known = calls.notna() & (calls.astype(str).str.strip() != "")
    if not known.any():
        return None
    weights = pd.to_numeric(obs["n_cells"], errors="coerce").fillna(1) if "n_cells" in obs.columns else pd.Series(1, index=obs.index)
    totals = weights[known].groupby(calls[known].astype(str)).sum()
    n = float(totals.sum())
    return {
        "unit": "cells" if ("n_cells" in obs.columns or screen.kind == "anndata") else screen.unit,
        "n": int(n),
        "fractions": {k: round(float(v) / n, 4) for k, v in totals.sort_values(ascending=False).items()},
        "recorded_for": round(float(weights[known].sum()) / float(weights.sum()), 4),
    }


def _measured_genes(screens: list[Screen]) -> dict[str, Any] | None:
    """Overlap of measured features (var_names) when every screen is AnnData."""
    if not all(s.adata is not None for s in screens):
        return None
    sets = {s.name: set(map(str, s.adata.var_names)) for s in screens}
    union = set().union(*sets.values())
    shared = set.intersection(*sets.values())
    return {"per_screen": {k: len(v) for k, v in sets.items()}, "shared": len(shared), "union": len(union)}


def compare_screens(paths: list[str | Path], names: list[str] | None = None) -> ComparisonReport:
    """Compare two or more screens (design files and/or AnnData) and explain the differences."""
    if len(paths) < 2:
        raise ValueError("compare_screens needs at least two screens")
    names = list(names) if names else [Path(p).stem for p in paths]
    seen: dict[str, int] = {}
    for i, n in enumerate(names):  # make names unique for display
        if n in seen:
            seen[n] += 1
            names[i] = f"{n}#{seen[n]}"
        else:
            seen[n] = 1
    screens = [load_screen(p, name=n) for p, n in zip(paths, names)]
    variables = [_compare_variable(screens, v) for v in VARIABLES if _relevant(screens, v)]

    targets = {s.name: _targets(s) for s in screens}
    union = set().union(*targets.values())
    common = set.intersection(*targets.values()) if targets else set()
    overlap = {
        "per_screen": {k: len(v) for k, v in targets.items()},
        "shared_targets": len(common),
        "union_targets": len(union),
        "jaccard": round(len(common) / len(union), 3) if union else None,
        "shared_examples": sorted(common)[:10],
        "pairwise": {},
    }
    names_ = [s.name for s in screens]
    if len(screens) > 2:
        for i, a in enumerate(names_):
            for b in names_[i + 1 :]:
                both = targets[a] & targets[b]
                overlap["pairwise"][f"{a}|{b}"] = {"shared": len(both), "examples": sorted(both)[:5]}

    summary = [v.note for v in variables if v.status != "shared"]
    summary += [v.note for v in variables if v.status == "shared" and v.guessed]
    summary += [v.note for v in variables if v.status == "shared" and not v.guessed]
    if union:
        summary.append(
            f"{len(common)} of {len(union)} targeted genes are perturbed in every screen "
            f"(Jaccard {overlap['jaccard']}); only these support a direct per-gene comparison."
        )
        if overlap["pairwise"]:
            pairs = [f"{k.replace('|', ' and ')} share {v['shared']}" for k, v in overlap["pairwise"].items()]
            summary.append("Pairwise, " + "; ".join(pairs) + " targeted genes.")
    else:
        summary.append("No target gene column was found, so perturbation overlap could not be computed.")
    combos = {s.name: _n_combinations(s) for s in screens}
    with_combos = {k: v for k, v in combos.items() if v}
    if with_combos:
        for name, n in with_combos.items():
            summary.append(
                f"{name} has {n} multi-gene perturbation{'s' if n != 1 else ''} (e.g. dual guides); "
                "compare them only with matching combinations, not with single-gene effects."
            )
    measured = _measured_genes(screens)
    if measured:
        per = ", ".join(f"{k} {v}" for k, v in measured["per_screen"].items())
        summary.append(
            f"Measured genes: {measured['shared']} of {measured['union']} are measured in every screen ({per}). "
            "Restrict to the shared genes before pooling expression profiles."
        )
    guide_qc = {s.name: _guide_qc(s) for s in screens}
    with_qc = {k: v for k, v in guide_qc.items() if v}
    for name, qc in with_qc.items():
        fr = ", ".join(f"{v:.0%} {k.replace('_', ' ')}" for k, v in qc["fractions"].items())
        summary.append(
            f"Guide assignment in {name}: {fr} (of {qc['n']} {qc['unit']}). Compare single-guide cells only, "
            "or the multiplets dilute and mix effects."
        )
    if with_qc and len(with_qc) < len(screens):
        lacking = [k for k, v in guide_qc.items() if not v]
        summary.append(
            f"Guide-assignment QC (multiplet / unassigned) is not recorded for {_join(lacking)}, so multiplet "
            "cells cannot be removed there and effects may be diluted relative to the others."
        )
    for s in screens:
        if "is_control" in s.obs.columns and not s.obs["is_control"].any():
            summary.append(f"{s.name} has no control rows/cells, so its effects cannot be put on a common baseline.")

    screen_info = [
        {"name": s.name, "path": str(s.path), "kind": s.kind, "n_rows": int(s.obs.shape[0]), "unit": s.unit,
         "schema_version": s.schema_version,
         "field_provenance": dict(Counter(p.get("status") for p in s.provenance.values()))}
        for s in screens
    ]
    return ComparisonReport(screen_info, variables, overlap, summary, measured, guide_qc)

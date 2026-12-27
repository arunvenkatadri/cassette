"""Leakage-safe train/validation/test splits.

A split holds out whole groups (every row/cell of a perturbation, cell line or
donor goes to exactly one split). Nothing is split at random across a group,
so a model is never tested on a perturbation/cell line/donor it saw in
training.

Combinatorial perturbations (e.g. 'SET_KLF1' in Norman 2019): by default a
perturbation hold-out deals out *genes*, and each label goes to the most
held-out split among its genes (test > val > train). A gene dealt to val/test
never appears in a train label, so every held-out label contains at least one
gene the model has not seen. Held-out combinations may still pair an unseen
gene with a train gene ("1 of 2 seen"); the summary counts them. Pass ``combos="label"`` to
treat each label as its own group instead (the "unseen combination of seen
genes" task); the summary then reports how many held-out combinations share
a gene with train.

Controls: when holding out perturbations, control rows/cells (non-targeting
etc.) are not a perturbation to be predicted. They are assigned to ``train``
by default so every split's baseline comes from training data; pass
``controls="exclude"`` to drop them from the assignment (split = ``None``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from .io import Screen, load_screen
from .schema import target_components

HoldoutBy = Literal["perturbation", "cell_line", "donor"]
HOLDOUT_COLUMNS: dict[str, str] = {
    "perturbation": "target_gene",
    "cell_line": "cell_line",
    "donor": "donor_id",
}


class LeakageError(RuntimeError):
    """A group appears in more than one split."""


@dataclass
class SplitResult:
    holdout_by: str
    group_column: str
    seed: int
    assignments: pd.Series  # index = row/cell id, value = split name or None
    groups: dict[str, list[str]]
    source: str | None = None
    combos: str = "components"
    n_combinations: int = 0
    combos_sharing_train_genes: int = 0
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        counts = self.assignments.value_counts(dropna=False)
        return {
            "source": self.source,
            "holdout_by": self.holdout_by,
            "group_column": self.group_column,
            "seed": self.seed,
            "n_groups": {k: len(v) for k, v in self.groups.items()},
            "n_rows": {str(k): int(v) for k, v in counts.items()},
            "groups": self.groups,
            "combos": self.combos,
            "n_combinations": self.n_combinations,
            "combos_sharing_train_genes": self.combos_sharing_train_genes,
            "warnings": self.warnings,
        }

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame({"id": self.assignments.index.astype(str), "split": self.assignments.to_numpy()})

    def write(self, path: str | Path) -> Path:
        """Write assignments as CSV, TSV, Parquet or JSON (by extension)."""
        path = Path(path)
        frame = self.to_frame()
        suffix = path.suffix.lower()
        if suffix == ".parquet":
            frame.to_parquet(path, index=False)
        elif suffix == ".json":
            import json

            path.write_text(json.dumps({**self.summary(), "assignments": dict(zip(frame["id"], frame["split"]))}, indent=2))
        else:
            frame.to_csv(path, index=False, sep="\t" if suffix in {".tsv", ".tab"} else ",")
        return path


def assign_groups(
    groups: list[str], fractions: dict[str, float], seed: int
) -> dict[str, list[str]]:
    """Shuffle groups and deal them out to splits so each split gets ~its fraction of groups.

    Every non-train split with a positive fraction gets at least one group, and
    train always keeps at least one.
    """
    rng = np.random.default_rng(seed)
    order = list(rng.permutation(sorted(groups)))
    n = len(order)
    out: dict[str, list[str]] = {}
    start = 0
    for name, frac in fractions.items():
        if name == "train" or frac <= 0:
            continue
        k = max(1, int(round(frac * n)))
        k = min(k, n - start - 1)  # leave at least one group for train
        if k < 1:
            raise ValueError(
                f"not enough {n} groups to give '{name}' at least one group and keep one for train"
            )
        out[name] = sorted(order[start : start + k])
        start += k
    out = {"train": sorted(order[start:]), **out}
    return out


def split_frame(
    obs: pd.DataFrame,
    holdout_by: HoldoutBy = "perturbation",
    test_fraction: float = 0.2,
    val_fraction: float = 0.0,
    seed: int = 0,
    controls: Literal["train", "exclude"] = "train",
    source: str | None = None,
    combos: Literal["components", "label"] = "components",
) -> SplitResult:
    if holdout_by not in HOLDOUT_COLUMNS:
        raise ValueError(f"holdout_by must be one of {sorted(HOLDOUT_COLUMNS)}, got {holdout_by!r}")
    if not 0 < test_fraction < 1 or not 0 <= val_fraction < 1 or test_fraction + val_fraction >= 1:
        raise ValueError("fractions must satisfy 0 < test, 0 <= val and test + val < 1")
    column = HOLDOUT_COLUMNS[holdout_by]
    if column not in obs.columns:
        raise ValueError(f"cannot hold out by {holdout_by}: no '{column}' column in the data")

    values = obs[column]
    missing = values.isna() | (values.astype(str).str.strip() == "")
    is_control = obs["is_control"].astype(bool) if "is_control" in obs.columns else pd.Series(False, index=obs.index)
    control_mask = is_control if holdout_by == "perturbation" else pd.Series(False, index=obs.index)
    if (missing & ~control_mask).any():
        n = int((missing & ~control_mask).sum())
        raise ValueError(
            f"{n} rows have no {column}; cannot place them in a group without risking leakage. "
            "Fill or drop them first."
        )

    if combos not in ("components", "label"):
        raise ValueError(f"combos must be 'components' or 'label', got {combos!r}")
    group_values = values[~control_mask].astype(str)
    groups = sorted(group_values.unique())
    fractions = {"train": 1 - test_fraction - val_fraction, "val": val_fraction, "test": test_fraction}
    parts = {g: target_components(g) for g in groups} if holdout_by == "perturbation" else {g: [g] for g in groups}
    combo_labels = [g for g in groups if len(parts[g]) > 1]
    if combo_labels and combos == "components":
        genes = sorted({p for ps in parts.values() for p in ps})
        gene_split = {g: name for name, gs in assign_groups(genes, fractions, seed).items() for g in gs}
        rank = {"train": 0, "val": 1, "test": 2}
        lookup = {g: max((gene_split[p] for p in parts[g]), key=rank.__getitem__) for g in groups}
        by_split = {name: sorted(g for g in groups if lookup[g] == name) for name in fractions if name in lookup.values() or name == "train"}
    else:
        by_split = assign_groups(groups, fractions, seed)
        lookup = {g: name for name, gs in by_split.items() for g in gs}
    train_genes = {p for g in by_split.get("train", []) for p in parts[g]}
    sharing = sum(1 for g in combo_labels if lookup[g] != "train" and set(parts[g]) & train_genes)

    assignments = pd.Series(values.astype(str).map(lookup).to_numpy(), index=obs.index, dtype=object)
    if control_mask.any():
        assignments[control_mask] = "train" if controls == "train" else None
        by_split["controls"] = sorted(values[control_mask].astype(str).unique())

    result = SplitResult(holdout_by, column, seed, assignments, by_split, source, combos, len(combo_labels), sharing)
    check_no_leakage(obs, result)
    result.warnings = _split_warnings(obs, result, fractions)
    return result


# Recorded variables that, if they differ completely between train and the
# held-out split, make the hold-out measure them instead of (or as well as) the
# held-out group.
CONFOUNDERS = ("protocol", "perturbation_type", "timepoint", "pool_id", "moi")


def _split_warnings(obs: pd.DataFrame, result: SplitResult, fractions: dict[str, float]) -> list[str]:
    out: list[str] = []
    n = len(result.assignments)
    counts = result.assignments.value_counts()
    for name in ("val", "test"):
        asked = fractions.get(name, 0)
        if asked <= 0 or n == 0:
            continue
        got = counts.get(name, 0) / n
        if got > 2 * asked or got < asked / 2:
            out.append(
                f"{name} holds {got:.0%} of rows but {asked:.0%} of {result.holdout_by} groups was asked for: "
                "groups differ a lot in size, so per-row metrics will be dominated by a few groups."
            )
    if result.holdout_by == "perturbation":
        return out
    for col in CONFOUNDERS:
        if col not in obs.columns:
            continue
        vals = obs[col].astype(str).str.strip()
        ok = ~vals.str.lower().isin({"", "nan", "none", "control"})
        train = set(vals[ok & (result.assignments == "train")])
        held = set(vals[ok & result.assignments.isin(["val", "test"])])
        if train and held and not train & held:
            out.append(
                f"held-out {result.holdout_by} is confounded with {col}: train has {', '.join(sorted(train)[:3])}; "
                f"val/test has {', '.join(sorted(held)[:3])}. Error on the held-out split mixes both effects."
            )
    return out


def check_no_leakage(obs: pd.DataFrame, result: SplitResult) -> None:
    """Raise :class:`LeakageError` if any held-out group lands in more than one split."""
    frame = pd.DataFrame({"group": obs[result.group_column].astype(str), "split": result.assignments})
    if "is_control" in obs.columns and result.holdout_by == "perturbation":
        frame = frame[~obs["is_control"].astype(bool).to_numpy()]
    frame = frame.dropna(subset=["split"])
    n_splits = frame.groupby("group")["split"].nunique()
    leaked = n_splits[n_splits > 1]
    if len(leaked):
        raise LeakageError(f"groups present in more than one split: {', '.join(leaked.index[:10])}")
    if result.holdout_by == "perturbation" and result.combos == "components" and result.n_combinations:
        pairs = frame.drop_duplicates()
        train_genes = {p for g in pairs.loc[pairs["split"] == "train", "group"] for p in target_components(g)}
        seen = [g for g, s in pairs.itertuples(index=False) if s != "train" and set(target_components(g)) <= train_genes]
        if seen:
            raise LeakageError(f"held-out perturbations whose genes are all seen in train: {', '.join(sorted(seen)[:10])}")


def make_splits(
    path_or_screen: str | Path | Screen,
    holdout_by: HoldoutBy = "perturbation",
    test_fraction: float = 0.2,
    val_fraction: float = 0.0,
    seed: int = 0,
    controls: Literal["train", "exclude"] = "train",
    combos: Literal["components", "label"] = "components",
) -> SplitResult:
    """Make a leakage-safe split for a design file or AnnData file."""
    screen = path_or_screen if isinstance(path_or_screen, Screen) else load_screen(path_or_screen)
    return split_frame(
        screen.obs,
        holdout_by=holdout_by,
        test_fraction=test_fraction,
        val_fraction=val_fraction,
        seed=seed,
        controls=controls,
        source=str(screen.path),
        combos=combos,
    )

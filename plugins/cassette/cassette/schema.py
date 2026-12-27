"""Screen design schema (version 2).

One row of a design file describes one perturbation reagent (a guide, a
dual-guide vector or a compound) as delivered to one sample: which genes and
elements it targets, how it was delivered, into which cells, where the
material went (plate/well, pool, 10x GEM well, sequencing run) and, for
cell-level tables, how confidently the guide was assigned.

Design files are CSV or TSV with a header row. Column names are matched
case-insensitively and common synonyms are accepted (``sgRNA`` for
``guide_id``, ``gene`` for ``target_gene`` and so on; see ``COLUMN_ALIASES``).
List-valued columns (``targets``, ``guides``) separate items with ``;``.

Schema versions
---------------
* **v1** (no ``schema_version`` column): one guide per row, a single
  ``target_gene`` label with combinations written as ``A+B`` (also ``A;B``,
  ``A|B`` and scPerturb's ``A_B``), MOI as a number only.
* **v2** (``schema_version`` column = 2): first-class lists of ``targets`` and
  ``guides``, ``target_element``, ``control_type``, ``cell_type``,
  ``gem_well``, qualitative MOI (``low``/``high``), per-cell guide-assignment
  QC and per-field provenance (see :class:`FieldStatus`).

v1 files still load: they are upgraded in memory (:func:`upgrade_table`), and
``cassette upgrade`` writes the upgraded file.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from enum import Enum
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

SCHEMA_VERSION = 2
"""Current design-schema version. Files without a ``schema_version`` column are version 1."""
SUPPORTED_SCHEMA_VERSIONS = (1, 2)


class PerturbationType(str, Enum):
    """How the perturbation was delivered."""

    CRISPR_KO = "crispr_ko"
    CRISPRI = "crispri"
    CRISPRA = "crispra"
    BASE_EDIT = "base_edit"
    PRIME_EDIT = "prime_edit"
    SHRNA = "shrna"
    SIRNA = "sirna"
    ORF = "orf_overexpression"
    COMPOUND = "compound"
    CONTROL = "control"

    @property
    def is_genetic(self) -> bool:
        return self not in (PerturbationType.COMPOUND, PerturbationType.CONTROL)


_PERTURBATION_ALIASES: dict[str, PerturbationType] = {
    "ko": PerturbationType.CRISPR_KO,
    "crisprko": PerturbationType.CRISPR_KO,
    "knockout": PerturbationType.CRISPR_KO,
    "crispri": PerturbationType.CRISPRI,
    "interference": PerturbationType.CRISPRI,
    "crispra": PerturbationType.CRISPRA,
    "activation": PerturbationType.CRISPRA,
    "base_editing": PerturbationType.BASE_EDIT,
    "prime_editing": PerturbationType.PRIME_EDIT,
    "orf": PerturbationType.ORF,
    "overexpression": PerturbationType.ORF,
    "drug": PerturbationType.COMPOUND,
    "small_molecule": PerturbationType.COMPOUND,
    "ctrl": PerturbationType.CONTROL,
    "non_targeting": PerturbationType.CONTROL,
}

# Labels that say "CRISPR" without saying which modality. scPerturb uses
# "CRISPR" for knockout, CRISPRi and CRISPRa screens alike, so these must not
# be read as knockout.
AMBIGUOUS_PERTURBATION_LABELS = frozenset({"crispr", "cas9", "crispr_cas9", "crispr_cas"})


def perturbation_key(value: Any) -> str:
    """Lower-case a perturbation-type label and replace spaces/dashes with underscores."""
    return re.sub(r"[\s\-]+", "_", str(value).strip().lower())


def normalise_perturbation_type(value: Any) -> str | None:
    """Return the canonical perturbation-type value for a label, or None if unknown or ambiguous."""
    key = perturbation_key(value)
    if key in AMBIGUOUS_PERTURBATION_LABELS:
        return None
    if key in _PERTURBATION_ALIASES:
        return _PERTURBATION_ALIASES[key].value
    return key if key in {p.value for p in PerturbationType} else None


CONTROL_TARGETS = frozenset(
    {
        "non-targeting",
        "nontargeting",
        "non_targeting",
        "nt",
        "negctrl",
        "control",
        "ctrl",
        "safe-targeting",
        "safe_targeting",
        "intergenic",
        "scramble",
        "scrambled",
        "dmso",
        "vehicle",
    }
)


class ControlType(str, Enum):
    """What kind of control a control row is.

    Non-targeting guides do not cut; safe-targeting guides cut at a neutral
    locus (intergenic, safe harbour), so they also carry the DNA-damage
    response of cutting. The two are not interchangeable baselines.
    """

    NON_TARGETING = "non_targeting"
    SAFE_TARGETING = "safe_targeting"
    OTHER = "other"


_CONTROL_TYPE_ALIASES: dict[str, ControlType] = {
    "non_targeting": ControlType.NON_TARGETING,
    "nontargeting": ControlType.NON_TARGETING,
    "nt": ControlType.NON_TARGETING,
    "negctrl": ControlType.NON_TARGETING,
    "scramble": ControlType.NON_TARGETING,
    "scrambled": ControlType.NON_TARGETING,
    "safe_targeting": ControlType.SAFE_TARGETING,
    "safe": ControlType.SAFE_TARGETING,
    "safe_harbor": ControlType.SAFE_TARGETING,
    "safe_harbour": ControlType.SAFE_TARGETING,
    "intergenic": ControlType.SAFE_TARGETING,
    "cutting_control": ControlType.SAFE_TARGETING,
    "other": ControlType.OTHER,
    "vehicle": ControlType.OTHER,
    "dmso": ControlType.OTHER,
}


def infer_control_type(label: Any) -> ControlType | None:
    """Control type implied by a control label ('non-targeting' -> non_targeting), or None if it does not say."""
    key = perturbation_key(label)
    key = re.sub(r"[_\d]+$", "", key) or key  # 'NegCtrl0', 'non-targeting_00186' -> stem
    return _CONTROL_TYPE_ALIASES.get(key)


class MoiLevel(str, Enum):
    """Qualitative MOI, for papers that say 'low MOI' but give no number."""

    LOW = "low"
    HIGH = "high"


class GuideAssignment(str, Enum):
    """Per-cell guide-calling outcome."""

    SINGLE = "single"  # one guide (or one vector) confidently assigned
    MULTIPLET = "multiplet"  # several guides/vectors or several cells in the droplet
    UNASSIGNED = "unassigned"  # no guide detected
    LOW_CONFIDENCE = "low_confidence"  # a guide was called but below the caller's confidence threshold


class FieldStatus(str, Enum):
    """Where a field's value came from (per-field provenance)."""

    READ = "read"  # read from the data file
    INFERRED = "inferred"  # derived from something in the file whose meaning had to be interpreted
    CURATED = "curated"  # not in the file; taken from the paper or another primary source
    GUESSED = "guessed"  # not in the file and not confirmed from a primary source
    MISSING = "missing"  # not available; left blank
    NOT_APPLICABLE = "not_applicable"  # does not apply (e.g. dose for a genetic screen)


_STATUS_ALIASES = {
    "auto": FieldStatus.READ,
    "file": FieldStatus.READ,
    "from_file": FieldStatus.READ,
    "derived": FieldStatus.INFERRED,
    "paper": FieldStatus.CURATED,
    "guess": FieldStatus.GUESSED,
    "n/a": FieldStatus.NOT_APPLICABLE,
    "na": FieldStatus.NOT_APPLICABLE,
    "not applicable": FieldStatus.NOT_APPLICABLE,
}


def parse_field_status(value: Any) -> FieldStatus:
    key = str(value).strip().lower()
    if key in _STATUS_ALIASES:
        return _STATUS_ALIASES[key]
    try:
        return FieldStatus(key.replace(" ", "_").replace("-", "_"))
    except ValueError:
        allowed = ", ".join(s.value for s in FieldStatus)
        raise ValueError(f"unknown provenance status {value!r}; expected one of: {allowed}") from None


class FieldProvenance(BaseModel):
    """Provenance declared for one field of a design (column-level default)."""

    model_config = ConfigDict(extra="ignore")

    status: FieldStatus
    source: str = ""
    note: str = ""

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, v: Any) -> Any:
        return parse_field_status(v) if not isinstance(v, FieldStatus) else v


# Canonical column -> accepted synonyms (after lower-casing and replacing
# spaces/dashes with underscores). Also used to find columns in AnnData.obs.
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "schema_version": (),
    "guide_id": ("guide", "sgrna", "sgrna_id", "grna", "guide_identity", "guide_name", "vector_id", "construct_id"),
    "guides": ("guide_ids", "sgrnas", "protospacers", "guide_pair", "guide_list"),
    "target_gene": ("gene", "target", "gene_symbol", "perturbation", "target_gene_symbol"),
    "targets": ("target_genes", "target_list", "perturbed_genes"),
    "target_element": ("element", "tss", "target_tss", "promoter", "targeted_element", "target_promoter"),
    "perturbation_type": ("perturbation_modality", "modality", "type"),
    "control_type": ("control_class", "control_kind"),
    "moi": ("multiplicity_of_infection",),
    "dose": ("dose_value", "concentration"),
    "dose_unit": ("dose_units", "concentration_unit"),
    "timepoint": ("time", "time_point", "timepoint_h"),
    "cell_line": ("cellline", "line", "cell_line_name"),
    "cell_type": ("celltype", "cell_state", "differentiation_state", "cell_identity"),
    "donor_id": ("donor", "individual", "patient_id"),
    "replicate": ("rep", "replicate_id", "biological_replicate"),
    "plate": ("plate_id",),
    "well": ("well_id", "well_position"),
    "pool_id": ("pool", "library", "library_id"),
    "gem_well": ("gem_group", "gemgroup", "gem_well_id", "lane", "10x_lane", "channel_10x"),
    "sequencing_run_id": ("seq_run", "sequencing_run", "run_id", "flowcell"),
    "protocol": ("chemistry", "assay", "protocol_id"),
    "guide_assignment": ("guide_call", "guide_assignment_status", "assignment_status"),
    "n_guides_detected": ("num_features", "guides_detected", "n_guides_called"),
    "guide_confidence": ("assignment_confidence", "guide_call_confidence", "guide_probability"),
}

NULL_TOKENS = frozenset({"", "na", "n/a", "nan", "none", "null", "-"})
PROVENANCE_SUFFIX = "_provenance"
"""Per-row provenance column for a field: ``timepoint_provenance`` holds the status of ``timepoint``."""
SIDECAR_SUFFIX = ".fields.json"
"""Column-level provenance sidecar: ``screen.csv`` -> ``screen.fields.json``."""

_WELL_RE = re.compile(r"^([A-Pa-p])0?([1-9]|1[0-9]|2[0-4])$")
_TIME_RE = re.compile(
    r"^\s*(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>m|min|mins|minutes?|h|hr|hrs|hours?|d|days?|w|wk|weeks?)?\s*$",
    re.IGNORECASE,
)
_UNIT_HOURS = {"m": 1 / 60, "h": 1.0, "d": 24.0, "w": 168.0}


def normalise_column_name(name: str) -> str:
    """Map a raw header to its canonical schema name if it is a known synonym."""
    key = re.sub(r"[\s\-]+", "_", str(name).strip().lower())
    if key in COLUMN_ALIASES:
        return key
    for canonical, aliases in COLUMN_ALIASES.items():
        if key in aliases:
            return canonical
    if key.endswith(PROVENANCE_SUFFIX):  # 'Time_provenance' -> 'timepoint_provenance'
        base = normalise_column_name(key[: -len(PROVENANCE_SUFFIX)])
        if base in COLUMN_ALIASES:
            return base + PROVENANCE_SUFFIX
    return key


def parse_timepoint_hours(value: Any) -> float:
    """Parse '48h', '2d', '7 days', '90min' or a bare number (hours) into hours."""
    if isinstance(value, (int, float)):
        return float(value)
    m = _TIME_RE.match(str(value))
    if not m:
        raise ValueError(f"cannot parse timepoint {value!r}; use e.g. '48h', '7d' or '90min'")
    unit = (m.group("unit") or "h").lower()[0]
    return float(m.group("num")) * _UNIT_HOURS[unit]


def is_control_target(target: Any) -> bool:
    return str(target).strip().lower() in CONTROL_TARGETS


# Separators for combinatorial (multi-gene) labels in the v1 ``target_gene``
# convention. '+' is what Cassette wrote; ';' and '|' are common in design
# files; '_' is scPerturb's convention (Norman 2019: 'SET_KLF1'). HGNC gene
# symbols never contain any of these.
_COMBO_SPLIT_RE = re.compile(r"[+;|_]")
# A v2 ``targets`` / ``guides`` list. '_' is not a separator here: guide names use it.
LIST_SEPARATOR = ";"
_TARGETS_SPLIT_RE = re.compile(r"[;+|]")
_GUIDES_SPLIT_RE = re.compile(r"[;|]")


def target_components(target: Any) -> list[str]:
    """Split a target label into its genes: 'SET_KLF1' -> ['SET', 'KLF1'].

    Control labels are returned whole. Components that are controls (e.g. the
    empty slot of a dual-guide vector) and repeats are dropped.
    """
    return _components(target, _COMBO_SPLIT_RE)


def _components(target: Any, splitter: re.Pattern[str]) -> list[str]:
    label = str(target).strip()
    if is_control_target(label):
        return [label]
    out: list[str] = []
    for part in splitter.split(label):
        part = part.strip()
        if part and not is_control_target(part) and part not in out:
            out.append(part)
    return out or [label]


def is_legacy_combination(label: Any) -> bool:
    """True if a v1 ``target_gene`` label encodes several genes ('A+B', 'A_B')."""
    return len(target_components(label)) > 1


def parse_list(value: Any, splitter: re.Pattern[str] = _GUIDES_SPLIT_RE) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [p.strip() for p in splitter.split(str(value)) if p.strip()]


def _is_blank(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and pd.isna(v):
        return True
    return isinstance(v, str) and v.strip().lower() in NULL_TOKENS


NonNegativeFloat = Annotated[float, Field(ge=0)]


class ScreenDesignRow(BaseModel):
    """One row of a screen design file (schema v2)."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    guide_id: str = Field(min_length=1, description="Reagent identifier, unique per pool: a guide, a dual-guide vector or a compound.")
    targets: list[str] = Field(min_length=1, description="Targeted gene(s), or one control label. Several genes = combinatorial perturbation. CSV: 'KLF1;SET'. A v1 'target_gene' column is read too, including its 'A+B' / 'A_B' convention.")
    perturbation_type: PerturbationType = Field(description="crispr_ko, crispri, crispra, base_edit, prime_edit, shrna, sirna, orf_overexpression, compound or control.")
    guides: list[str] = Field(default_factory=list, description="The individual guides this reagent carries, e.g. both sgRNAs of a dual-guide vector. CSV: 'g1;g2'.")
    target_element: str | None = Field(default=None, description="Which element of the gene is targeted: a TSS/promoter such as 'P1', 'P2', 'P1P2', a transcript or an enhancer.")
    control_type: ControlType | None = Field(default=None, description="For controls: non_targeting, safe_targeting or other. Inferred from labels such as 'non-targeting' when blank.")
    moi: NonNegativeFloat | MoiLevel | None = Field(default=None, description="Multiplicity of infection: a number, or 'low'/'high' when the source gives no number.")
    dose: float | None = Field(default=None, ge=0, description="Dose for compound perturbations.")
    dose_unit: str | None = Field(default=None, description="Unit for dose, e.g. uM.")
    timepoint: float | None = Field(default=None, ge=0, description="Hours after perturbation. Accepts '48h', '7d'.")
    cell_line: str | None = Field(default=None, description="Cell line name, e.g. K562 or WTC11.")
    cell_type: str | None = Field(default=None, description="Cell type or differentiation state, e.g. 'iPSC-induced neuron'; separate from the parent cell line.")
    donor_id: str | None = Field(default=None, description="Donor identifier (primary cells).")
    replicate: int | None = Field(default=None, ge=1, description="Biological replicate number; accepts 'rep2'. Not a 10x lane.")
    plate: str | None = Field(default=None, description="Plate identifier (arrayed screens).")
    well: str | None = Field(default=None, description="Well position, normalised to e.g. A01.")
    pool_id: str | None = Field(default=None, description="Guide pool / library identifier.")
    gem_well: str | None = Field(default=None, description="10x lane / GEM well / gem group. Not a sequencing run and not a biological replicate.")
    sequencing_run_id: str | None = Field(default=None, description="Sequencing run or flowcell.")
    protocol: str | None = Field(default=None, description="Assay/chemistry, e.g. '10x 3p v3.1 + CROP-seq'.")
    guide_assignment: GuideAssignment | None = Field(default=None, description="Per-cell guide call: single, multiplet, unassigned or low_confidence. Inferred from n_guides_detected when blank.")
    n_guides_detected: int | None = Field(default=None, ge=0, description="Per-cell number of guides (or vectors) detected.")
    guide_confidence: float | None = Field(default=None, ge=0, le=1, description="Per-cell guide-assignment confidence, 0-1.")

    @model_validator(mode="before")
    @classmethod
    def _blank_to_none(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = {k: (None if _is_blank(v) else v) for k, v in data.items()}
        if out.get("targets") is None and out.get("target_gene") is not None:
            out["targets"] = target_components(out["target_gene"])  # v1 label convention
        return out

    @field_validator("targets", mode="before")
    @classmethod
    def _targets(cls, v: Any) -> Any:
        if isinstance(v, str):
            return _components(v, _TARGETS_SPLIT_RE)
        return v

    @field_validator("guides", mode="before")
    @classmethod
    def _guides(cls, v: Any) -> Any:
        return [] if v is None else parse_list(v)

    @field_validator("perturbation_type", mode="before")
    @classmethod
    def _perturbation_alias(cls, v: Any) -> Any:
        if isinstance(v, str):
            key = perturbation_key(v)
            if key in AMBIGUOUS_PERTURBATION_LABELS:
                raise ValueError(
                    f"perturbation type {v!r} is ambiguous: it could be crispr_ko, crispri or crispra, "
                    "which have different effect sizes; record the modality explicitly"
                )
            return _PERTURBATION_ALIASES.get(key, key)
        return v

    @field_validator("control_type", mode="before")
    @classmethod
    def _control_type(cls, v: Any) -> Any:
        if isinstance(v, str):
            ct = _CONTROL_TYPE_ALIASES.get(perturbation_key(v))
            if ct is None:
                allowed = ", ".join(c.value for c in ControlType)
                raise ValueError(f"unknown control type; expected one of: {allowed}")
            return ct
        return v

    @field_validator("moi", mode="before")
    @classmethod
    def _moi(cls, v: Any) -> Any:
        if isinstance(v, str):
            key = v.strip().lower().removesuffix(" moi").removesuffix("_moi")
            if key in {m.value for m in MoiLevel}:
                return MoiLevel(key)
            try:
                v = float(key)
            except ValueError:
                raise ValueError("MOI must be a number or 'low' / 'high'") from None
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0:
            raise ValueError("Input should be greater than or equal to 0")
        return v

    @field_validator("guide_assignment", mode="before")
    @classmethod
    def _assignment(cls, v: Any) -> Any:
        if isinstance(v, str):
            key = perturbation_key(v)
            key = {"singlet": "single", "doublet": "multiplet", "multiple": "multiplet", "none": "unassigned",
                   "no_guide": "unassigned", "low": "low_confidence", "ambiguous": "low_confidence"}.get(key, key)
            return key
        return v

    @field_validator("timepoint", mode="before")
    @classmethod
    def _timepoint(cls, v: Any) -> Any:
        return None if v is None else parse_timepoint_hours(v)

    @field_validator("replicate", mode="before")
    @classmethod
    def _replicate(cls, v: Any) -> Any:
        if isinstance(v, str):
            m = re.fullmatch(r"(?:rep|r|replicate)?_?\s*(\d+)", v.strip(), re.IGNORECASE)
            if m:
                return int(m.group(1))
        return v

    @field_validator("well")
    @classmethod
    def _well(cls, v: str | None) -> str | None:
        if v is None:
            return v
        m = _WELL_RE.match(v)
        if not m:
            raise ValueError(f"well {v!r} is not a plate position like 'A01' (rows A-P, columns 1-24)")
        return f"{m.group(1).upper()}{int(m.group(2)):02d}"

    @model_validator(mode="after")
    def _infer(self) -> ScreenDesignRow:
        if self.control_type is None and self.is_control:
            self.control_type = infer_control_type(self.targets[0]) if len(self.targets) == 1 else None
        if self.guide_assignment is None and self.n_guides_detected is not None:
            n = self.n_guides_detected
            self.guide_assignment = (
                GuideAssignment.UNASSIGNED if n == 0 else GuideAssignment.SINGLE if n == 1 else GuideAssignment.MULTIPLET
            )
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def target_gene(self) -> str:
        """Perturbation label: the single target, or the targets joined with '+'."""
        return "+".join(self.targets)

    @property
    def is_control(self) -> bool:
        return (
            self.perturbation_type is PerturbationType.CONTROL
            or self.control_type is not None
            or (len(self.targets) == 1 and is_control_target(self.targets[0]))
        )

    @property
    def is_combination(self) -> bool:
        return len(self.targets) > 1 and not self.is_control

    def to_record(self) -> dict[str, Any]:
        """Flat, table-friendly dict: lists joined with ';', enums as values."""
        d = self.model_dump(mode="json")
        d["targets"] = LIST_SEPARATOR.join(self.targets)
        d["guides"] = LIST_SEPARATOR.join(self.guides) or None
        d["n_targets"] = len(self.targets) if not self.is_control else 0
        d["n_guides"] = len(self.guides) or None
        return d


REQUIRED_COLUMNS = ("guide_id", "targets", "perturbation_type")
"""Required fields. ``targets`` is satisfied by a v1 ``target_gene`` column."""
FIELDS = tuple(ScreenDesignRow.model_fields)
"""Value fields of a design row (the fields that carry provenance)."""
SCHEMA_COLUMNS = ("schema_version", *FIELDS, "target_gene")
"""Columns the schema recognises (besides per-field ``<field>_provenance`` columns)."""
FIELD_ALIASES_FOR_PROVENANCE = {"target_gene": "targets"}


def is_provenance_column(column: str) -> bool:
    if not column.endswith(PROVENANCE_SUFFIX):
        return False
    base = column[: -len(PROVENANCE_SUFFIX)]
    return FIELD_ALIASES_FOR_PROVENANCE.get(base, base) in FIELDS


def provenance_field(column: str) -> str:
    base = column[: -len(PROVENANCE_SUFFIX)]
    return FIELD_ALIASES_FOR_PROVENANCE.get(base, base)


def sidecar_path(design_path: str | Path) -> Path:
    """Column-level provenance file for a design: ``screen.csv`` -> ``screen.fields.json``."""
    p = Path(design_path)
    return p.with_name(p.stem + SIDECAR_SUFFIX)


def read_sidecar(design_path: str | Path) -> dict[str, FieldProvenance]:
    """Read ``<design>.fields.json`` (``{"fields": {field: {status, source, note}}}``) if it exists."""
    path = sidecar_path(design_path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    fields = data.get("fields", data)
    out: dict[str, FieldProvenance] = {}
    for name, entry in fields.items():
        if not isinstance(entry, dict) or "status" not in entry:
            continue
        canonical = normalise_column_name(name)
        canonical = FIELD_ALIASES_FOR_PROVENANCE.get(canonical, canonical)
        if canonical in FIELDS:
            out[canonical] = FieldProvenance.model_validate(entry)
    return out


def summarise_statuses(statuses: Counter[str]) -> str:
    """Dominant status of a field across rows.

    The most common status among rows where the field applies; ``not_applicable``
    only if it applies to no row. Ties go to the more cautious status (guessed first).
    """
    order = [FieldStatus.GUESSED, FieldStatus.INFERRED, FieldStatus.CURATED, FieldStatus.READ, FieldStatus.MISSING]
    applicable = {k: v for k, v in statuses.items() if k != FieldStatus.NOT_APPLICABLE.value and v}
    if not applicable:
        return FieldStatus.NOT_APPLICABLE.value if statuses else FieldStatus.MISSING.value
    top = max(applicable.values())
    return next(s.value for s in order if applicable.get(s.value, 0) == top)


def read_table(path: str | Path) -> pd.DataFrame:
    """Read a CSV/TSV design file as strings, with canonical column names.

    The separator is chosen from the extension (``.tsv``/``.tab``/``.txt`` are
    tab-separated) and otherwise sniffed from the header line.
    """
    path = Path(path)
    df = pd.read_csv(path, sep=_separator(path), dtype=str, keep_default_na=False, comment=None)
    df.columns = [normalise_column_name(c) for c in df.columns]
    return df


def _separator(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".tsv", ".tab", ".txt"}:
        return "\t"
    if suffix == ".csv":
        return ","
    with path.open() as fh:
        header = fh.readline()
    return "\t" if header.count("\t") > header.count(",") else ","


def table_schema_version(df: pd.DataFrame) -> int:
    """Declared schema version of a raw table (1 when there is no ``schema_version`` column)."""
    if "schema_version" not in df.columns:
        return 1
    values = {str(v).strip() for v in df["schema_version"] if not _is_blank(v)}
    if len(values) != 1:
        raise ValueError(f"schema_version must have one value for the whole file, got {sorted(values) or 'none'}")
    (value,) = values
    try:
        version = int(float(value))
    except ValueError:
        raise ValueError(f"schema_version must be an integer, got {value!r}") from None
    if version not in SUPPORTED_SCHEMA_VERSIONS:
        raise ValueError(
            f"schema_version {version} is not supported (this Cassette reads {SUPPORTED_SCHEMA_VERSIONS}); "
            "upgrade Cassette"
        )
    return version


def _inferred_control_value(label: Any) -> str:
    if _is_blank(label) or not is_control_target(label):
        return ""
    ct = infer_control_type(label)
    return ct.value if ct else ""


def upgrade_table(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Upgrade a raw (string) v1 design table to v2. Returns the new table and what changed.

    * ``target_gene`` becomes ``targets``; v1 combination labels ('A+B', 'A_B')
      become lists ('A;B').
    * ``control_type`` is filled for control labels that say which kind they
      are ('non-targeting', 'safe-targeting', 'intergenic'), with
      ``control_type_provenance`` = inferred.
    * ``schema_version`` = 2 is added as the first column.

    Other columns are kept as they are. A v2 table is returned unchanged.
    """
    if table_schema_version(df) == SCHEMA_VERSION:
        return df.copy(), []
    out = df.copy()
    notes: list[str] = []
    if "target_gene" in out.columns and "targets" not in out.columns:
        labels = out["target_gene"]
        combos = labels.map(lambda v: not _is_blank(v) and is_legacy_combination(v))
        out["targets"] = labels.map(lambda v: v if _is_blank(v) else LIST_SEPARATOR.join(target_components(v)))
        out = out.drop(columns="target_gene")
        cols = list(out.columns)
        cols.insert(list(df.columns).index("target_gene"), cols.pop(cols.index("targets")))
        out = out[cols]
        notes.append("renamed target_gene to targets")
        if combos.any():
            examples = ", ".join(sorted(set(labels[combos]))[:3])
            notes.append(f"{int(combos.sum())} row(s): v1 combination labels ({examples}) became target lists")
    if "targets" in out.columns:
        inferred = out["targets"].map(_inferred_control_value)
        current = out["control_type"] if "control_type" in out.columns else pd.Series("", index=out.index)
        fill = current.map(_is_blank) & (inferred != "")
        if fill.any():
            out["control_type"] = current.where(~fill, inferred)
            prov = out["control_type_provenance"] if "control_type_provenance" in out.columns else pd.Series("", index=out.index)
            out["control_type_provenance"] = prov.where(~fill, FieldStatus.INFERRED.value)
            notes.append(f"{int(fill.sum())} control row(s): control_type inferred from the target label")
    out.insert(0, "schema_version", str(SCHEMA_VERSION))
    notes.append(f"schema_version set to {SCHEMA_VERSION}")
    return out, notes


def upgrade_sidecar(design_path: str | Path, output_path: str | Path) -> Path | None:
    """Copy ``<design>.fields.json`` next to ``output_path`` with v2 field names and statuses."""
    src = sidecar_path(design_path)
    if not src.exists():
        return None
    data = json.loads(src.read_text())
    fields = data.get("fields", data)
    new_fields = {}
    for name, entry in fields.items():
        canonical = FIELD_ALIASES_FOR_PROVENANCE.get(normalise_column_name(name), normalise_column_name(name))
        if isinstance(entry, dict) and "status" in entry:
            entry = {**entry, "status": parse_field_status(entry["status"]).value}
        new_fields[canonical] = entry
    data = {**data, "schema_version": SCHEMA_VERSION, "fields": new_fields} if "fields" in data else {
        "schema_version": SCHEMA_VERSION, "fields": new_fields}
    dest = sidecar_path(output_path)
    dest.write_text(json.dumps(data, indent=2) + "\n")
    return dest


def upgrade_design(path: str | Path, output_path: str | Path | None = None, *, overwrite: bool = False) -> dict[str, Any]:
    """Write a v2 copy of a design file (default ``<stem>.v2<suffix>``) and its provenance sidecar.

    An existing output (or sidecar) is not replaced unless ``overwrite`` is true.
    """
    path = Path(path)
    out = Path(output_path) if output_path else path.with_name(f"{path.stem}.v2{path.suffix}")
    if out.resolve() == path.resolve():
        raise ValueError("refusing to overwrite the input; give a different output path")
    if not overwrite:
        targets = [out] + ([sidecar_path(out)] if sidecar_path(path).exists() else [])
        existing = [t for t in targets if t.exists()]
        if existing:
            raise FileExistsError(f"{', '.join(str(t) for t in existing)} already exists; choose another output or allow overwriting (--force)")
    df = read_table(path)
    from_version = table_schema_version(df)
    upgraded, notes = upgrade_table(df)
    upgraded.to_csv(out, sep=_separator(out), index=False)
    sidecar = upgrade_sidecar(path, out)
    return {
        "input": str(path),
        "output": str(out),
        "from_version": from_version,
        "to_version": SCHEMA_VERSION,
        "changes": notes or ["already schema v2; copied unchanged"],
        "sidecar": str(sidecar) if sidecar else None,
    }


def load_design(path: str | Path) -> tuple[pd.DataFrame, Any]:
    """Load and type a design file; return ``(table, validation report)``.

    Raises ``DesignError`` if any row is invalid. The table has one typed row
    per input row: the schema fields (lists joined with ';'), ``target_gene``
    (the perturbation label), ``n_targets``, ``n_guides``, ``is_control``,
    then any extra columns from the file as strings.
    """
    from .validate import validate_design  # local import: validate depends on schema

    report = validate_design(path)
    if not report.ok:
        raise DesignError(report)
    raw = read_table(path)
    typed = pd.DataFrame([r.to_record() for r in report.rows])
    typed["is_control"] = [r.is_control for r in report.rows]
    extras = [c for c in raw.columns if c not in SCHEMA_COLUMNS and c not in typed.columns]
    for c in extras:
        typed[c] = raw[c].to_numpy()
    typed.attrs["schema_version"] = SCHEMA_VERSION
    typed.attrs["field_provenance"] = report.field_provenance
    return typed, report


def load_design_table(path: str | Path) -> pd.DataFrame:
    """Load and type a design file, raising ``DesignError`` if any row is invalid.

    Use :func:`cassette.validate.validate_design` for a line-by-line report.
    """
    return load_design(path)[0]


class DesignError(ValueError):
    """Raised when a design file fails validation."""

    def __init__(self, report: Any) -> None:
        self.report = report
        first = "; ".join(str(e) for e in report.errors[:3])
        more = f" (+{len(report.errors) - 3} more)" if len(report.errors) > 3 else ""
        super().__init__(f"{report.source}: {len(report.errors)} error(s): {first}{more}")

"""Validate a design file against the schema, line by line.

Three severities:

* ``error``: the row (or file) does not satisfy the schema. The file cannot be
  loaded until these are fixed.
* ``warning``: valid, but metadata that downstream models need is missing, or
  something looks inconsistent.
* ``info``: worth knowing, no action required.

Line numbers are 1-based file lines: the header is line 1, the first data row
is line 2.

The report also carries per-field provenance: for every schema field, how
many rows have a value that was read from the file, inferred, curated from
the paper, guessed, missing or not applicable. Statuses come from
``<field>_provenance`` columns (per row), then from the ``<design>.fields.json``
sidecar (per column), and otherwise default to ``read`` for a value present
in the file and ``missing`` for a blank.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from .schema import (
    FIELDS,
    NULL_TOKENS,
    PROVENANCE_SUFFIX,
    REQUIRED_COLUMNS,
    SCHEMA_COLUMNS,
    SCHEMA_VERSION,
    FieldProvenance,
    FieldStatus,
    PerturbationType,
    ScreenDesignRow,
    is_legacy_combination,
    is_provenance_column,
    parse_field_status,
    provenance_field,
    read_sidecar,
    read_table,
    sidecar_path,
    summarise_statuses,
    table_schema_version,
)

Level = Literal["error", "warning", "info"]

# Metadata that is optional in the schema but that perturbation-response models
# rely on, with the reason shown to the user.
MODEL_METADATA: dict[str, str] = {
    "cell_line": "models condition on cellular context; effects rarely transfer across lines",
    "timepoint": "response magnitude depends on time since perturbation",
    "replicate": "needed to estimate noise and to keep replicates out of both train and test",
    "sequencing_run_id": "needed to model or correct batch effects (a gem_well also serves as the batch unit)",
}
GENETIC_METADATA = {"moi": "MOI determines how many cells carry multiple guides"}
COMPOUND_METADATA = {
    "dose": "dose-response models need the dose",
    "dose_unit": "doses are not comparable without a unit",
}


@dataclass
class Issue:
    level: Level
    message: str
    line: int | None = None
    column: str | None = None

    def __str__(self) -> str:
        where = f"line {self.line}" if self.line is not None else "file"
        col = f" [{self.column}]" if self.column else ""
        return f"{where}{col}: {self.message}"

    def to_dict(self) -> dict[str, Any]:
        return {"level": self.level, "line": self.line, "column": self.column, "message": self.message}


@dataclass
class ValidationReport:
    source: str
    n_rows: int = 0
    issues: list[Issue] = field(default_factory=list)
    rows: list[ScreenDesignRow] = field(default_factory=list, repr=False)
    missing_model_metadata: dict[str, int] = field(default_factory=dict)
    schema_version: int | None = None  # as declared by the file (1 = no schema_version column)
    field_provenance: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, level: Level, message: str, line: int | None = None, column: str | None = None) -> None:
        self.issues.append(Issue(level, message, line, column))

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "ok": self.ok,
            "n_rows": self.n_rows,
            "n_errors": len(self.errors),
            "n_warnings": len(self.warnings),
            "schema_version": self.schema_version,
            "upgraded_to": SCHEMA_VERSION if self.schema_version == 1 else None,
            "missing_model_metadata": self.missing_model_metadata,
            "field_provenance": self.field_provenance,
            "issues": [i.to_dict() for i in self.issues],
        }

    def provenance_counts(self) -> dict[str, int]:
        """How many fields are mostly read / inferred / curated / guessed / missing / not applicable."""
        return dict(Counter(p["status"] for p in self.field_provenance.values()))

    def to_text(self) -> str:
        status = "OK" if self.ok else "INVALID"
        lines = [
            f"{self.source}: {status} - {self.n_rows} rows, "
            f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)"
        ]
        for issue in sorted(self.issues, key=lambda i: (i.line or 0, i.level)):
            lines.append(f"  {issue.level.upper():7} {issue}")
        if self.missing_model_metadata:
            lines.append("  Rows missing model metadata:")
            for col, n in self.missing_model_metadata.items():
                lines.append(f"    {col}: {n}/{self.n_rows}")
        notable = {f: p for f, p in self.field_provenance.items()
                   if p["status"] in ("inferred", "curated", "guessed")}
        if notable:
            lines.append("  Field provenance (values not simply read from the file):")
            for f, p in notable.items():
                src = f" - {p['source']}" if p.get("source") else ""
                lines.append(f"    {f}: {p['status']}{src}")
        return "\n".join(lines)


def _format_pydantic_error(err: dict[str, Any]) -> tuple[str | None, str]:
    column = str(err["loc"][0]) if err.get("loc") else None
    msg = err["msg"]
    if msg.startswith("Value error, "):
        msg = msg[len("Value error, ") :]
    if err["type"] == "enum" and column == "perturbation_type":
        allowed = ", ".join(p.value for p in PerturbationType)
        msg = f"unknown perturbation type; expected one of: {allowed}"
    if err["type"] == "missing" or (err.get("input", "") is None):
        msg = "required value is missing"
    value = err.get("input")
    if err["type"] != "missing" and value is not None and not isinstance(value, dict):
        msg = f"{msg} (got {value!r})"
    return column, msg


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip().lower() in NULL_TOKENS)


# Fields whose value the row model fills in when the file leaves it blank.
_MODEL_INFERRED = {"control_type", "guide_assignment"}
# Fields that a guessed value makes unsafe to train on or pool without checking.
_KEY_FIELDS = (*REQUIRED_COLUMNS, *MODEL_METADATA, *GENETIC_METADATA, *COMPOUND_METADATA, "protocol", "cell_type")


def _auto_not_applicable(name: str, record: dict[str, Any], row: ScreenDesignRow | None) -> bool:
    ptype = row.perturbation_type if row is not None else None
    if name in ("dose", "dose_unit"):
        return ptype is not None and ptype is not PerturbationType.COMPOUND
    if name == "moi":
        return ptype is PerturbationType.COMPOUND
    if name == "control_type":
        return row is not None and not row.is_control
    if name == "target_element":
        return row is not None and row.is_control
    return False


def _field_provenance(
    report: ValidationReport,
    records: list[dict[str, Any]],
    typed: dict[int, ScreenDesignRow],
    sidecar: dict[str, FieldProvenance],
    present: set[str],
) -> None:
    """Count, per field, where each row's value came from; flag guessed key fields."""
    prov_cols = {provenance_field(c): c for c in present if is_provenance_column(c)}
    counts: dict[str, Counter[str]] = {f: Counter() for f in FIELDS}
    conflicts: dict[str, int] = defaultdict(int)
    bad_status: dict[str, list[int]] = defaultdict(list)
    for idx, record in enumerate(records):
        row = typed.get(idx)
        for name in FIELDS:
            raw = record.get(name)
            if name == "targets" and _is_blank(raw):
                raw = record.get("target_gene")
            explicit = None
            cell = str(record.get(prov_cols[name]) or "").strip() if name in prov_cols else ""
            if cell:  # 'n/a' here means not_applicable, not blank
                try:
                    explicit = parse_field_status(cell)
                except ValueError:
                    bad_status[name].append(idx + 2)
            declared = explicit or (sidecar[name].status if name in sidecar else None)
            if _is_blank(raw):
                if name in _MODEL_INFERRED and row is not None and getattr(row, name) is not None:
                    status = FieldStatus.INFERRED
                elif declared in (FieldStatus.MISSING, FieldStatus.NOT_APPLICABLE):
                    status = declared
                elif _auto_not_applicable(name, record, row):
                    status = FieldStatus.NOT_APPLICABLE
                else:
                    status = FieldStatus.MISSING
            else:
                status = declared or FieldStatus.READ
                if status in (FieldStatus.MISSING, FieldStatus.NOT_APPLICABLE):
                    conflicts[name] += 1
                    status = FieldStatus.READ
            counts[name][status.value] += 1
    for name, lines in bad_status.items():
        allowed = ", ".join(s.value for s in FieldStatus)
        report.add("error", f"unknown provenance status on {len(lines)} rows ({_line_ranges(lines)}); expected one of: "
                   f"{allowed}", line=lines[0], column=name + PROVENANCE_SUFFIX)
    for name, n in conflicts.items():
        report.add("warning", f"{n} rows have a value although provenance says missing/not applicable; counted as read",
                   line=1, column=name)
    out: dict[str, dict[str, Any]] = {}
    for name in FIELDS:
        entry: dict[str, Any] = {"status": summarise_statuses(counts[name]), "counts": dict(counts[name])}
        if name in sidecar:
            entry["source"] = sidecar[name].source
            entry["note"] = sidecar[name].note
        out[name] = entry
    report.field_provenance = out
    for name in _KEY_FIELDS:
        c = counts.get(name, Counter())
        src = f" ({sidecar[name].source})" if name in sidecar and sidecar[name].source else ""
        if c.get("guessed"):
            report.add("warning", f"value is a guess on {c['guessed']} of {report.n_rows} rows{src}: not from the source data and "
                       "not confirmed from a primary source; confirm it before training on or pooling this screen",
                       line=1, column=name)
        elif c.get("inferred") and name not in _MODEL_INFERRED:
            report.add("info", f"value is inferred on {c['inferred']} of {report.n_rows} rows{src}", line=1, column=name)


def _missing_model_metadata(record: dict[str, Any]) -> list[str]:
    """Model-relevant columns that are blank or absent in a raw row."""
    needed = dict(MODEL_METADATA)
    try:
        ptype = PerturbationType(ScreenDesignRow._perturbation_alias(record.get("perturbation_type")))
    except (ValueError, TypeError):
        ptype = None
    if ptype is not None and ptype.is_genetic:
        needed.update(GENETIC_METADATA)
    elif ptype is PerturbationType.COMPOUND:
        needed.update(COMPOUND_METADATA)
    missing = [c for c in needed if _is_blank(record.get(c))]
    if "dose_unit" in missing and not _is_blank(record.get("dose")):
        missing.remove("dose_unit")  # reported as an error instead
    if "sequencing_run_id" in missing and not _is_blank(record.get("gem_well")):
        missing.remove("sequencing_run_id")  # a 10x lane is a finer batch unit than a run
    return missing


# Above this many rows with the same missing-metadata warning, report one
# warning with line ranges instead of one per row (real screens have 10^5 rows).
MAX_ROW_WARNINGS = 10


def _line_ranges(lines: list[int], shown: int = 5) -> str:
    """[2, 3, 4, 9] -> 'lines 2-4, 9'."""
    ranges: list[tuple[int, int]] = []
    for ln in lines:
        if ranges and ln == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], ln)
        else:
            ranges.append((ln, ln))
    text = ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in ranges[:shown])
    if len(ranges) > shown:
        text += f", ... ({len(ranges) - shown} more ranges)"
    return f"lines {text}"


def validate_design(path: str | Path) -> ValidationReport:
    """Validate a CSV/TSV design file and return a line-by-line report."""
    path = Path(path)
    report = ValidationReport(source=str(path))
    try:
        df = read_table(path)
    except FileNotFoundError:
        report.add("error", "file not found")
        return report
    except Exception as exc:  # pandas raises many parser error types
        report.add("error", f"could not parse file as CSV/TSV: {exc}")
        return report

    report.n_rows = len(df)
    if report.n_rows == 0:
        report.add("error", "no data rows", line=1)
        return report

    # --- header checks -------------------------------------------------
    dupes = sorted({c for c in df.columns if list(df.columns).count(c) > 1})
    for c in dupes:
        report.add("error", "column appears more than once (after resolving synonyms)", line=1, column=c)
    if dupes:
        return report
    try:
        report.schema_version = table_schema_version(df)
    except ValueError as exc:
        report.add("error", str(exc), line=1, column="schema_version")
        return report
    if report.schema_version == 1:
        report.add(
            "info",
            f"no schema_version column: read as schema v1 and upgraded to v{SCHEMA_VERSION} in memory "
            "(`cassette upgrade` writes a v2 file)",
            line=1,
        )
    present_or_alias = set(df.columns) | ({"targets"} if "target_gene" in df.columns else set())
    missing_required = [c for c in REQUIRED_COLUMNS if c not in present_or_alias]
    for c in missing_required:
        report.add("error", "required column is missing" + (" (targets, or target_gene)" if c == "targets" else ""),
                   line=1, column=c)
    if missing_required:
        return report
    if "targets" in df.columns and "target_gene" in df.columns:
        report.add("info", "both targets and target_gene columns: targets is used, target_gene only where targets is blank", line=1)
    extra = [c for c in df.columns if c not in SCHEMA_COLUMNS and not is_provenance_column(c)]
    if extra:
        report.add("info", f"extra columns kept as additional metadata: {', '.join(extra)}", line=1)

    present = set(df.columns)
    if "donor_id" not in present:
        report.add("info", "no donor_id column; fine for cell lines, required for primary cells", line=1)
    try:
        sidecar = read_sidecar(path)
    except Exception as exc:  # malformed JSON or unknown status
        report.add("error", f"could not read provenance sidecar {sidecar_path(path).name}: {exc}", line=None)
        sidecar = {}

    # --- row checks ----------------------------------------------------
    missing_counts: dict[str, int] = defaultdict(int)
    missing_lines: dict[str, list[int]] = defaultdict(list)  # message -> lines, reported after the loop
    records = df.to_dict(orient="records")
    typed: dict[int, ScreenDesignRow] = {}
    legacy_combos: list[int] = []
    for idx, record in enumerate(records):
        line = idx + 2
        # Missing-metadata accounting uses the raw values so that rows with
        # errors elsewhere are still counted.
        missing = _missing_model_metadata(record)
        for c in missing:
            missing_counts[c] += 1
        # Absent columns are reported once on the header line instead.
        missing_here = [c for c in missing if c in present]
        if missing_here:
            missing_lines[f"missing metadata models need: {', '.join(missing_here)}"].append(line)
        if _is_blank(record.get("targets")) and not _is_blank(record.get("target_gene")) \
                and is_legacy_combination(record["target_gene"]):
            legacy_combos.append(line)

        try:
            row = ScreenDesignRow.model_validate(record)
        except ValidationError as exc:
            for err in exc.errors():
                column, msg = _format_pydantic_error(err)
                report.add("error", msg, line=line, column=column)
            continue
        report.rows.append(row)
        typed[idx] = row
        if row.dose is not None and row.dose_unit is None:
            report.add("error", "dose given without dose_unit", line=line, column="dose_unit")

    for message, lines in missing_lines.items():
        if len(lines) <= MAX_ROW_WARNINGS:
            for ln in lines:
                report.add("warning", message, line=ln)
        else:
            report.add("warning", f"{message} on {len(lines)} rows ({_line_ranges(lines)})", line=lines[0])
    report.missing_model_metadata = dict(missing_counts)
    reasons = {**MODEL_METADATA, **GENETIC_METADATA, **COMPOUND_METADATA}
    for col in missing_counts:
        if col not in present:
            report.add("warning", f"column absent; models need it: {reasons[col]}", line=1, column=col)
    if legacy_combos:
        report.add(
            "info",
            f"{len(legacy_combos)} rows write a combination in target_gene ('A+B' / 'A_B', the v1 convention); "
            f"read as a targets list. Schema v2 has a targets column ('A;B') for this ({_line_ranges(legacy_combos)})",
            line=legacy_combos[0],
            column="target_gene",
        )
    _field_provenance(report, records, typed, sidecar, present)

    if report.errors:
        return report

    # --- cross-row checks (only on a clean file) -----------------------
    guide_targets: dict[tuple[str | None, str], dict[str, int]] = defaultdict(dict)
    for idx, row in enumerate(report.rows):
        guide_targets[(row.pool_id, row.guide_id)].setdefault(row.target_gene, idx + 2)
    for (pool, guide), targets in guide_targets.items():
        if len(targets) > 1:
            first_lines = ", ".join(f"{t} (line {ln})" for t, ln in targets.items())
            where = f" in pool {pool}" if pool else ""
            report.add(
                "error",
                f"guide {guide}{where} is assigned to more than one target: {first_lines}",
                line=max(targets.values()),
                column="target_gene",
            )

    if not any(r.is_control for r in report.rows):
        report.add(
            "warning",
            "no control rows (e.g. targets 'non-targeting', a control_type, or perturbation_type 'control'); "
            "effect estimates need a control baseline",
        )
    replicates = {r.replicate for r in report.rows if r.replicate is not None}
    if len(replicates) == 1:
        report.add("info", "only one replicate present; noise cannot be estimated from this design")
    return report

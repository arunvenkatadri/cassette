"""Trace an exported dataset back to its inputs.

Reads the JSON manifest written by :func:`cassette.export.export`, re-checks
the SHA-256 of the output and of every input that is still reachable, and
follows inputs that were themselves exported (have their own manifest) to
build the full lineage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ._name import MANIFEST_SUFFIX
from .storage import sha256sum

MAX_DEPTH = 20


def find_manifest(path: str | Path) -> Path:
    """Return the manifest for a data file (or the path itself if it is a manifest)."""
    path = Path(path)
    if path.name.endswith(MANIFEST_SUFFIX):
        if not path.exists():
            raise FileNotFoundError(path)
        return path
    candidate = Path(str(path) + MANIFEST_SUFFIX)
    if candidate.exists():
        return candidate
    raise FileNotFoundError(
        f"no provenance manifest for {path} (expected {candidate.name}); was it written by `export`?"
    )


def _check(path: Path | None, expected: str) -> str:
    if path is None or not path.exists():
        return "not_found"
    return "verified" if sha256sum(path) == expected else "changed"


def _input_location(entry: dict[str, Any], manifest_dir: Path) -> Path | None:
    for raw in (entry.get("resolved_path"), entry.get("path")):
        if not raw:
            continue
        p = Path(raw)
        for candidate in (p, manifest_dir / p) if not p.is_absolute() else (p,):
            if candidate.exists():
                return candidate
    return None


def trace(path: str | Path, _depth: int = 0, _seen: set[Path] | None = None) -> dict[str, Any]:
    """Return the lineage of an exported file as a nested dict."""
    seen = _seen if _seen is not None else set()
    manifest_path = find_manifest(path).resolve()
    manifest = json.loads(manifest_path.read_text())
    seen.add(manifest_path)
    data_path = Path(str(manifest_path)[: -len(MANIFEST_SUFFIX)])
    out = manifest["outputs"][0]

    inputs = []
    for entry in manifest.get("inputs", []):
        location = _input_location(entry, manifest_path.parent)
        node: dict[str, Any] = {
            "path": entry.get("path"),
            "kind": entry.get("kind"),
            "sha256": entry.get("sha256"),
            "status": _check(location, entry.get("sha256", "")),
            "upstream": None,
        }
        if location is not None and _depth < MAX_DEPTH:
            try:
                upstream_manifest = find_manifest(location).resolve()
            except FileNotFoundError:
                upstream_manifest = None
            if upstream_manifest is not None and upstream_manifest not in seen:
                node["upstream"] = trace(location, _depth + 1, seen)
        inputs.append(node)

    return {
        "file": str(data_path),
        "manifest": str(manifest_path),
        "created_at": manifest.get("created_at"),
        "tool": manifest.get("tool"),
        "versions": manifest.get("versions", {}),
        "output_status": _check(data_path, out.get("sha256", "")),
        "transformations": manifest.get("transformations", []),
        "schema_version": manifest.get("schema_version", 1),
        "field_provenance": manifest.get("field_provenance", {}),
        "guessed_fields": manifest.get("guessed_fields", {}),
        "inputs": inputs,
    }


_STATUS = {"verified": "checksum OK", "changed": "CHANGED since export", "not_found": "not found"}


def trace_to_text(node: dict[str, Any], indent: int = 0) -> str:
    pad = "  " * indent
    v = node.get("versions", {})
    lines = [
        f"{pad}{node['file']} ({_STATUS[node['output_status']]})",
        f"{pad}  made {node.get('created_at')} by {node.get('tool')} {v.get('cassette-bio') or ''}".rstrip()
        + f" (anndata {v.get('anndata')}, scanpy {v.get('scanpy')})",
    ]
    prov = node.get("field_provenance") or {}
    if prov:
        by_status: dict[str, list[str]] = {}
        for f, p in prov.items():
            by_status.setdefault(p.get("status", "?"), []).append(f)
        shown = [f"{st} {len(by_status[st])}" for st in ("read", "inferred", "curated", "guessed", "missing", "not_applicable")
                 if st in by_status]
        lines.append(f"{pad}  schema v{node.get('schema_version')}; fields: " + ", ".join(shown))
        for st in ("guessed", "curated", "inferred"):
            if st in by_status:
                lines.append(f"{pad}    {st}: " + ", ".join(
                    f + (f" ({prov[f]['source']})" if prov[f].get("source") else "") for f in by_status[st]))
    for t in node["transformations"]:
        params = ", ".join(f"{k}={val}" for k, val in t.items() if k != "step" and not isinstance(val, dict))
        lines.append(f"{pad}  step: {t['step']}" + (f" ({params})" if params else ""))
    for inp in node["inputs"]:
        lines.append(f"{pad}  input: {inp['path']} [{inp['kind']}] sha256 {inp['sha256'][:12]}... {_STATUS[inp['status']]}")
        if inp["upstream"]:
            lines.append(trace_to_text(inp["upstream"], indent + 2))
    return "\n".join(lines)

import json

import pytest

from cassette.cli import main
from cassette.export import export
from cassette.provenance import find_manifest, trace


def test_trace_single_hop(good_design, tmp_path):
    out = tmp_path / "a.parquet"
    export(good_design, out, holdout_by="perturbation")
    lineage = trace(out)
    assert lineage["output_status"] == "verified"
    assert lineage["inputs"][0]["status"] == "verified"
    assert lineage["inputs"][0]["upstream"] is None
    assert "make_splits" in [t["step"] for t in lineage["transformations"]]
    assert trace(find_manifest(out))["file"] == lineage["file"]


def test_trace_multi_hop_and_tamper(k562_h5ad, tmp_path):
    first = tmp_path / "first.h5ad"
    export(k562_h5ad, first)
    second = tmp_path / "second.parquet"
    export(first, second, holdout_by="donor", test_fraction=0.34)
    lineage = trace(second)
    upstream = lineage["inputs"][0]["upstream"]
    assert upstream and upstream["inputs"][0]["path"] == str(k562_h5ad)
    # change the intermediate file: its checksum no longer matches
    first.write_bytes(first.read_bytes() + b"\0")
    lineage = trace(second)
    assert lineage["inputs"][0]["status"] == "changed"
    assert lineage["inputs"][0]["upstream"]["output_status"] == "changed"


def test_missing_manifest(good_design):
    with pytest.raises(FileNotFoundError):
        trace(good_design)


def test_trace_cli(good_design, tmp_path, capsys):
    out = tmp_path / "a.h5ad"
    export(good_design, out)
    assert main(["trace", str(out)]) == 0
    text = capsys.readouterr().out
    assert "checksum OK" in text and "validate_design" in text
    assert main(["trace", str(out), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["output_status"] == "verified"
    out.write_bytes(b"tampered")
    assert main(["trace", str(out)]) == 1

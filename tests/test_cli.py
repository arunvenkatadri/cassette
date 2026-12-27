import json

import pytest

from cassette.cli import main


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("cassette ")


def test_schema(capsys):
    assert main(["schema", "--json"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["schema_version"] == 2
    cols = [r["column"] for r in schema["columns"]]
    assert cols[:3] == ["guide_id", "targets", "perturbation_type"]
    assert {"guides", "target_element", "control_type", "cell_type", "gem_well", "guide_assignment"} <= set(cols)
    targets = next(r for r in schema["columns"] if r["column"] == "targets")
    assert "target_gene" in targets["synonyms"]
    assert "guessed" in schema["provenance_statuses"]


def test_validate_exit_codes(good_design, broken_design, capsys):
    assert main(["validate", str(good_design)]) == 0
    assert "OK" in capsys.readouterr().out
    assert main(["validate", str(broken_design)]) == 1
    out = capsys.readouterr().out
    assert "line 4 [perturbation_type]" in out


def test_validate_strict(data_dir, tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("guide_id,target_gene,perturbation_type\ng1,MYC,crispri\nnt,non-targeting,control\n")
    assert main(["validate", str(p)]) == 0
    assert main(["validate", "--strict", str(p)]) == 1


def test_compare_json(good_design, rpe1_design, capsys):
    assert main(["compare", str(good_design), str(rpe1_design), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "cell_line" in data["differ"]


def test_split_and_export(good_design, tmp_path, capsys):
    out = tmp_path / "split.csv"
    assert main(["split", str(good_design), "--by", "perturbation", "-o", str(out)]) == 0
    assert out.exists()
    assert "leakage check: passed" in capsys.readouterr().out
    h5 = tmp_path / "x.h5ad"
    assert main(["export", str(good_design), str(h5), "--split-by", "perturbation"]) == 0
    assert (tmp_path / "x.h5ad.provenance.json").exists()


def test_user_errors_exit_2(good_design, capsys):
    assert main(["split", str(good_design), "--by", "donor"]) == 2
    assert "cassette: error" in capsys.readouterr().err


def test_upgrade_refuses_to_overwrite_unless_forced(good_design, tmp_path, capsys):
    out = tmp_path / "v2.csv"
    assert main(["upgrade", str(good_design), "-o", str(out)]) == 0
    out.write_text("precious\n")
    capsys.readouterr()
    assert main(["upgrade", str(good_design), "-o", str(out)]) == 2
    assert "already exists" in capsys.readouterr().err
    assert out.read_text() == "precious\n"
    assert main(["upgrade", str(good_design), "-o", str(out), "--force"]) == 0
    assert out.read_text() != "precious\n"


def test_upgrade_refuses_existing_sidecar(data_dir, tmp_path):
    design = tmp_path / "d.csv"
    design.write_text("guide_id,target_gene,perturbation_type\ng1,MYC,crispri\n")
    design.with_suffix(".fields.json").write_text('{"fields": {"moi": {"status": "curated"}}}')
    out = tmp_path / "v2.csv"
    out.with_suffix(".fields.json").write_text("{}")
    assert main(["upgrade", str(design), "-o", str(out)]) == 2
    assert not out.exists()
    assert out.with_suffix(".fields.json").read_text() == "{}"
    assert main(["upgrade", str(design), "-o", str(out), "--force"]) == 0
    assert "curated" in out.with_suffix(".fields.json").read_text()


@pytest.mark.parametrize("name", ["x.h5ad", "x.parquet"])
def test_export_refuses_to_overwrite_unless_forced(good_design, tmp_path, capsys, name):
    out = tmp_path / name
    assert main(["export", str(good_design), str(out)]) == 0
    first = out.read_bytes()
    capsys.readouterr()
    assert main(["export", str(good_design), str(out), "--split-by", "perturbation"]) == 2
    assert "already exists" in capsys.readouterr().err
    assert out.read_bytes() == first
    # a leftover manifest alone is also enough to refuse
    out.unlink()
    assert main(["export", str(good_design), str(out)]) == 2
    assert not out.exists()
    assert main(["export", str(good_design), str(out), "--force"]) == 0
    assert out.exists()


def test_export_python_api_overwrite_flag(good_design, tmp_path):
    from cassette import export

    out = tmp_path / "o.parquet"
    export(good_design, out)
    with pytest.raises(FileExistsError):
        export(good_design, out)
    export(good_design, out, overwrite=True)

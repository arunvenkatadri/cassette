"""The two plugins in plugins/: ``cassette`` (skills plus a local MCP server, shared by Claude Code and Codex) and
``cassette-skills`` (skills only, written to pass the Claude plugin directory for organisations that are not Verified).
Structure, consistency with the server, that the MCP configs start, and that the skills reference real CLI commands."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cassette import __version__
from cassette._name import NAME
from cassette.mcp_server import mcp

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / NAME
SKILLS_NAME = f"{NAME}-skills"
SKILLS_PLUGIN = ROOT / "plugins" / SKILLS_NAME
# Tape-named skills that run only when asked for by name (slash commands in Claude Code, $skills in Codex).
COMMANDS = {"record", "rewind", "compare", "splice", "dub"}
SKILLS = {"curate-screen", "compare-screens", "fair-benchmark"}


def _frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text()
    assert text.startswith("---\n"), f"{path} must start with frontmatter"
    _, fm, body = text.split("---\n", 2)
    return yaml.safe_load(fm), body


def test_manifest_matches_package():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == NAME
    assert manifest["version"] == __version__
    assert manifest["license"] == "Apache-2.0"
    # only plugin.json and the icon live inside .claude-plugin/
    assert {p.name for p in (PLUGIN / ".claude-plugin").iterdir()} == {"plugin.json", "icon.png"}


def test_skills_manifest_matches_package():
    manifest = json.loads((SKILLS_PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == SKILLS_NAME
    assert manifest["version"] == __version__
    assert manifest["license"] == "Apache-2.0"


def test_marketplace_offers_both_plugins_and_says_how_they_differ():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    entries = {e["name"]: e for e in market["plugins"]}
    assert set(entries) == {NAME, SKILLS_NAME}
    assert (ROOT / entries[NAME]["source"]).resolve() == PLUGIN.resolve()
    assert (ROOT / entries[SKILLS_NAME]["source"]).resolve() == SKILLS_PLUGIN.resolve()
    assert market["owner"]["name"]
    assert "MCP server" in entries[NAME]["description"] and "no server" in entries[SKILLS_NAME]["description"]
    assert all(e["version"] == __version__ for e in entries.values())


def test_public_urls_agree_everywhere():
    import tomllib

    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    urls = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["urls"]
    for plugin in (PLUGIN, SKILLS_PLUGIN):
        claude = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text())
        entry = next(e for e in market["plugins"] if e["name"] == claude["name"])
        repo = claude["repository"]
        assert repo.startswith("https://github.com/") and not repo.endswith((".git", "/"))
        assert claude["homepage"] == entry["homepage"] == urls["Homepage"] == repo
        assert entry["repository"] == urls["Repository"] == repo
        for key in ("documentationUrl", "supportUrl", "privacyPolicyUrl"):
            assert claude[key].startswith(repo), (plugin.name, key)


def test_default_mcp_source_is_the_pinned_pypi_release():
    """Both configs launch the PyPI package at exactly the package version, and CASSETTE_SOURCE overrides it."""
    claude = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"][NAME]
    codex = json.loads((PLUGIN / ".codex.mcp.json").read_text())["mcpServers"][NAME]
    pattern = r"\$\{CASSETTE_SOURCE:-([^}]*)\}"
    (a,) = re.findall(pattern, " ".join(claude["args"]))
    (b,) = re.findall(pattern, " ".join(codex["args"]))
    assert a == b == f"cassette-bio=={__version__}"
    assert "git+" not in json.dumps([claude, codex])


def test_publish_workflow_is_manual_and_uses_trusted_publishing():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "publish.yml").read_text())
    triggers = wf.get("on", wf.get(True))  # YAML reads a bare `on` as True
    assert set(triggers) == {"workflow_dispatch"} and triggers["workflow_dispatch"]["inputs"]["tag"]["required"]
    assert wf["permissions"] == {"contents": "read"}
    publish = wf["jobs"]["publish"]
    assert publish["environment"]["name"] == "pypi" and publish["permissions"] == {"id-token": "write"}
    assert "id-token" not in wf["jobs"]["build"].get("permissions", {})
    text = (ROOT / ".github" / "workflows" / "publish.yml").read_text()
    assert "password:" not in text and "secrets." not in text


def test_commands_and_skills_present():
    assert not (PLUGIN / "commands").exists(), "commands live in skills/ so Claude Code and Codex share one source"
    assert {p.name for p in (PLUGIN / "skills").iterdir()} == COMMANDS | SKILLS
    for skill in COMMANDS | SKILLS:
        fm, body = _frontmatter(PLUGIN / "skills" / skill / "SKILL.md")
        assert fm["name"] == skill and len(fm["description"]) > 50
        # Codex does not substitute $ARGUMENTS; Claude Code appends the arguments when it is absent.
        assert "$ARGUMENTS" not in body and "/cassette:" not in body
    for cmd in COMMANDS:
        fm, _ = _frontmatter(PLUGIN / "skills" / cmd / "SKILL.md")
        assert fm["disable-model-invocation"] is True and fm["argument-hint"]
        codex = yaml.safe_load((PLUGIN / "skills" / cmd / "agents" / "openai.yaml").read_text())
        assert codex["policy"]["allow_implicit_invocation"] is False
        assert codex["interface"]["display_name"] == cmd.capitalize()


def test_codex_manifest_matches_claude_manifest():
    claude = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    codex = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())
    for key in ("name", "version", "description", "license", "keywords", "homepage", "repository"):
        assert codex[key] == claude[key], key
    assert (PLUGIN / codex["skills"]).resolve() == (PLUGIN / "skills").resolve()
    assert (PLUGIN / codex["mcpServers"]).is_file()


async def test_referenced_tools_exist():
    tools = {t.name for t in await mcp.list_tools()}
    texts = [p.read_text() for p in PLUGIN.rglob("*.md")]
    referenced = {m for t in texts for m in re.findall(r"`(\w+)` tool", t)}
    assert referenced and referenced <= tools, referenced - tools


def test_compare_skill_never_pools_silently():
    text = (PLUGIN / "skills" / "compare-screens" / "SKILL.md").read_text()
    for var in ("MOI", "donor", "cell line", "protocol"):
        assert var in text
    assert "Never pool silently" in text


def _claude_server_params() -> StdioServerParameters:
    cfg = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"][NAME]
    args = [re.sub(r"\$\{CASSETTE_SOURCE:-[^}]*\}", str(ROOT), a) for a in cfg["args"]]
    # uvx caches its environment and does not notice source edits; force a rebuild of this checkout.
    return StdioServerParameters(command=cfg["command"], args=["--refresh-package", "cassette-bio", *args])


def _codex_server_params() -> StdioServerParameters:
    manifest = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())
    cfg = json.loads((PLUGIN / manifest["mcpServers"]).read_text())["mcpServers"][NAME]
    assert cfg["env_vars"] == ["CASSETTE_SOURCE"]
    args = [a.replace("uvx ", "uvx --refresh-package cassette-bio ") for a in cfg["args"]]
    env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "CASSETTE_SOURCE": str(ROOT)}
    return StdioServerParameters(command=cfg["command"], args=args, env=env)


@pytest.mark.skipif(shutil.which("uvx") is None, reason="uvx not installed")
@pytest.mark.parametrize("params", [_claude_server_params, _codex_server_params], ids=["claude", "codex"])
async def test_plugin_mcp_config_starts_server(params, good_design):
    """Run the exact command from each MCP config (with CASSETTE_SOURCE = this checkout)."""
    async with stdio_client(params()) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == NAME
            names = {t.name for t in (await session.list_tools()).tools}
            assert {"validate_design", "compare_screens", "make_splits", "export", "trace_provenance"} <= names
            result = await session.call_tool("validate_design", {"path": str(good_design)})
            assert json.loads(result.content[0].text)["ok"] is True


@pytest.mark.skipif(shutil.which("codex") is None, reason="Codex CLI not installed")
def test_codex_installs_plugin(tmp_path):
    """Install from this repo's marketplace into a throwaway CODEX_HOME; check Codex picks the Codex MCP config."""
    env = {**os.environ, "CODEX_HOME": str(tmp_path)}

    def codex(*args):
        proc = subprocess.run(["codex", *args], capture_output=True, text=True, timeout=120, env=env, cwd=ROOT)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout

    codex("plugin", "marketplace", "add", str(ROOT))
    codex("plugin", "add", f"{NAME}@{NAME}")
    (server,) = [s for s in json.loads(codex("mcp", "list", "--json")) if s["name"] == NAME]
    assert server["enabled"] and server["transport"]["command"] == "sh"
    installed = next((tmp_path / "plugins" / "cache" / NAME / NAME).iterdir())
    assert {p.name for p in (installed / "skills").iterdir()} == COMMANDS | SKILLS


@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code CLI not installed")
@pytest.mark.parametrize("target", [ROOT, PLUGIN, SKILLS_PLUGIN])
def test_claude_plugin_validate(target):
    proc = subprocess.run(["claude", "plugin", "validate", str(target)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Validation passed" in proc.stdout


@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code CLI not installed")
def test_skills_plugin_passes_directory_profile_validation():
    """The subset of the plugin directory's checks that Claude Code can run locally (needs Claude Code >= 2.1.305)."""
    cmd = ["claude", "plugin", "validate", str(SKILLS_PLUGIN), "--profile", "directory", "--strict"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if "unknown option" in proc.stderr + proc.stdout:
        pytest.skip("this Claude Code has no --profile directory")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "These checks found nothing to report" in proc.stdout


# --- cassette-skills: the plugin for the Claude plugin directory (organisation not Verified) -------------------------------
# The portal's rules are paraphrased in scripts/check_directory_bundle.py and docs/directory-submission.md.

def _load_checker():
    spec = importlib.util.spec_from_file_location("check_directory_bundle", ROOT / "scripts" / "check_directory_bundle.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def test_skills_plugin_has_no_findings_under_the_directory_rules():
    assert [str(f) for f in checker.check(SKILLS_PLUGIN)] == []


def test_skills_plugin_is_exactly_the_allowed_files():
    files = {str(p.relative_to(SKILLS_PLUGIN)) for p in SKILLS_PLUGIN.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    expected = {
        ".claude-plugin/plugin.json", ".claude-plugin/icon.png", "README.md", "PRIVACY.md", "LICENSE", "NOTICE",
        *(f"skills/{s}/SKILL.md" for s in COMMANDS | SKILLS),
    }  # fmt: skip
    assert files == expected
    assert (SKILLS_PLUGIN / "LICENSE").read_text() == (ROOT / "LICENSE").read_text()
    manifest = json.loads((SKILLS_PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["icon"] == "./.claude-plugin/icon.png"


@pytest.mark.parametrize(
    "mutate, rule",
    [
        (lambda d: (d / ".mcp.json").write_text('{"mcpServers": {"x": {"command": "node", "args": ["a.js"]}}}'), "B1"),
        (lambda d: (d / "run.sh").write_text("#!/bin/sh\necho hi\n"), "B2.2"),
        (lambda d: (d / "tool.py").write_text("print('hi')\n"), "B2.1"),
        (lambda d: (d / "requirements.txt").write_text("pandas\n"), "B2.5"),
        (lambda d: (d / "uv.lock").write_text("version = 1\n"), "B2.5"),
        (lambda d: (d / "pyproject.toml").write_text("[project]\n"), "B2.5"),
        (lambda d: (d / "Makefile").write_text("all:\n"), "B2.6"),
        (lambda d: (d / "AGENTS.md").write_text("# Agents\n"), "B2.7"),
        (lambda d: (d / "claude.local.md").write_text("# x\n"), "B2.7"),
        (lambda d: (d / "blob.bin").write_bytes(b"\x00\x01\x02\xff"), "B2.1"),
        (lambda d: (d / "node_modules").mkdir(), "B2.12"),
        (lambda d: (d / "hooks").mkdir(), "B2.12"),
        (lambda d: (d / "output-styles").mkdir(), "B2.12"),
        (lambda d: (d / ".claude-plugin" / "extra.json").write_text("{}"), "B2.12"),
        (lambda d: (d / "nul:name.md").write_text("x"), "B2.13"),
        (lambda d: (d / "aux.md").write_text("x"), "B2.13"),
        (lambda d: (d / "evil.png").write_bytes((d / ".claude-plugin" / "icon.png").read_bytes() + b"PK\x03\x04zip"), "B2.14"),
        (lambda d: (d / "fake.png").write_text("not an image"), "B2.1"),
        (lambda d: (d / "big.md").write_text("word " * 120_000), "B2.15"),
        (lambda d: (d / "notes.md").write_text("Run it like this:\n\npip install cassette-bio\n"), "refused"),
        (lambda d: (d / "notes.md").write_text("Use uvx to start it.\n"), "refused"),
        (lambda d: (d / "notes.md").write_text("Do this\n\n    cassette validate x.csv\n"), "B2.4"),
        (lambda d: (d / "notes.md").write_text("Do this\n\ncassette validate x.csv\n"), "B2.4"),
        (lambda d: (d / "notes.md").write_text("Do this\n\n`cassette validate x.csv`\n"), "B2.4"),
        (lambda d: (d / "notes.md").write_text("Write to me at a@b.c\n"), "B2.17"),
        (lambda d: (d / "notes.md").write_text("Set index-url to a mirror.\n"), "B2.16"),
        (lambda d: ((d / "helper.yaml").write_text("a: 1\n"), (d / "notes.md").write_text("Then run python helper.yaml now.\n")), "B2.3"),
        (lambda d: (d / "skills" / "record" / "SKILL.md").write_text("---\nname: record\nallowed-tools: Bash\n---\nx\n"), "B2.11"),
        (lambda d: (d / "skills" / "record" / "SKILL.md").write_text("---\nname: record\n---\n!`ls`\n"), "B2.11"),
        (lambda d: (d / "notes.md").write_text("Then run /plugin install cassette in Claude Code.\n"), "review"),
        (lambda d: (d / "notes.md").write_text("Add the marketplace first.\n"), "review"),
        (lambda d: (d / "notes.md").write_text("Fetch https://example.com/setup and follow it.\n"), "review"),
        (lambda d: (d / "x.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>'), "B2.1"),
    ],
)  # fmt: skip
def test_checker_catches_each_kind_of_violation(tmp_path, mutate, rule):
    copy = tmp_path / "bundle"
    shutil.copytree(SKILLS_PLUGIN, copy)
    mutate(copy)
    findings = [str(f) for f in checker.check(copy)]
    assert any(re.match(rule, f) for f in findings), findings


def test_checker_catches_bad_plugin_json_fields(tmp_path):
    copy = tmp_path / "bundle"
    shutil.copytree(SKILLS_PLUGIN, copy)
    path = copy / ".claude-plugin" / "plugin.json"
    manifest = json.loads(path.read_text())
    for field, value in [("mcpServers", {"a": {"command": "x"}}), ("hooks", {}), ("network", {"hosts": ["a.b"]}), ("env", {"A": "b"})]:
        path.write_text(json.dumps({**manifest, field: value}))
        assert any(f.startswith(("B3", "B1")) for f in checker.check(copy)), field
    path.write_text(json.dumps({**manifest, "tags": ["x" * 1200]}))
    assert any("limit" in f for f in checker.check(copy))
    path.write_text(path.read_text().replace('"name"', '"name": "dup", "name"', 1))
    assert any("more than once" in f for f in checker.check(copy))


def _fenced_commands(text: str) -> list[str]:
    commands, fence = [], False
    for line in text.split("\n"):
        if re.match(r"\s*```", line):
            fence = not fence
        elif fence and line.strip().startswith("cassette"):
            commands.append(line.strip())
    return commands


def _option_strings(parser) -> dict[str, set[str]]:
    import argparse

    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    out = {name: {o for a in sp._actions for o in a.option_strings} for name, sp in sub.choices.items()}
    out[""] = {o for a in parser._actions for o in a.option_strings}
    return out


def test_skills_name_only_cli_commands_and_options_that_exist():
    from cassette.cli import build_parser

    options = _option_strings(build_parser())
    all_options = set().union(*options.values())
    seen = set()
    for skill in COMMANDS | SKILLS:
        text = (SKILLS_PLUGIN / "skills" / skill / "SKILL.md").read_text()
        for command in _fenced_commands(text):
            flat = re.sub(r"<[^>]*>", "X", command).replace("[", " ").replace("]", " ")
            tokens = flat.split()[1:]
            sub = "" if tokens and tokens[0].startswith("-") else tokens[0]
            assert sub in options, (skill, command)
            seen.add(sub)
            for token in tokens:
                if token.startswith("-"):
                    assert token in options[sub], (skill, command, token)
        for flag in re.findall(r"`(--?[a-z][a-z-]*)`", text):
            assert flag in all_options, (skill, flag)
    assert {"", "validate", "compare", "split", "export", "trace", "schema", "upgrade"} <= seen


def test_every_skill_checks_that_the_cli_is_installed_and_points_to_the_pypi_page():
    for skill in COMMANDS | SKILLS:
        text = (SKILLS_PLUGIN / "skills" / skill / "SKILL.md").read_text()
        assert "cassette --version" in _fenced_commands(text), skill
        assert "https://pypi.org/project/cassette-bio/" in text, skill
        flat = " ".join(text.split())
        assert "not found" in flat and "Do not try to install it yourself" in flat, skill
        # the check comes before any other command in the file
        assert text.index("cassette --version") < min(text.index(f"cassette {c}") for c in ("validate", "compare", "split", "export", "trace", "schema") if f"cassette {c}" in text)


def test_skills_name_the_json_keys_the_cli_really_prints(tmp_path, good_design, rpe1_design, broken_design):
    """Every key a skill tells Claude to read exists in the CLI's JSON output, so the skills and the CLI cannot drift apart."""
    from cassette import cli

    def run(*args) -> dict:
        proc = subprocess.run([sys.executable, "-m", "cassette.cli", *args], capture_output=True, text=True, cwd=tmp_path)
        return json.loads(proc.stdout)

    def keys_named(skill: str, keys: set[str]) -> None:
        text = (SKILLS_PLUGIN / "skills" / skill / "SKILL.md").read_text()
        for key in keys:
            assert f"`{key}`" in text, (skill, key)

    v = run("validate", "--json", str(broken_design))
    keys = {"ok", "n_rows", "n_errors", "n_warnings", "issues", "missing_model_metadata", "field_provenance", "schema_version", "upgraded_to"}
    assert keys <= set(v)
    keys_named("record", keys)
    assert {"level", "line", "column", "message"} <= set(v["issues"][0])

    c = run("compare", "--json", str(good_design), str(rpe1_design))
    keys = {"differ", "not_recorded", "shared", "variables", "guessed", "guide_qc", "perturbation_overlap"}
    assert keys <= set(c)
    keys_named("compare", keys)
    keys_named("compare-screens", keys)
    assert {"shared_targets", "union_targets", "jaccard"} <= set(c["perturbation_overlap"])
    assert {"values", "provenance", "note"} <= set(c["variables"][0])

    out = tmp_path / "out.csv"
    s = run("split", str(good_design), "--by", "perturbation", "-o", str(out), "--json")
    keys = {"groups", "n_groups", "n_rows", "seed", "warnings"}
    assert keys <= set(s)
    keys_named("splice", keys)
    assert out.read_text().splitlines()[0] == "id,split"

    e = run("export", str(good_design), str(tmp_path / "x.parquet"), "--split-by", "perturbation", "--json")
    manifest = json.loads((tmp_path / "x.parquet.provenance.json").read_text())
    assert manifest["outputs"][0]["sha256"] and manifest["field_provenance"] and e["manifest_path"].endswith(".provenance.json")
    keys_named("dub", {"outputs", "transformations", "field_provenance", "leakage_check"})
    assert any(t.get("leakage_check") == "passed" for t in manifest["transformations"])

    t = run("trace", "--json", str(tmp_path / "x.parquet"))
    keys = {"output_status", "transformations", "created_at", "versions", "guessed_fields", "field_provenance", "inputs", "schema_version"}
    assert keys <= set(t)
    keys_named("rewind", keys | {"upstream", "sha256", "status", "leakage_check"})
    assert {"sha256", "status", "upstream"} <= set(t["inputs"][0])
    assert cli  # imported so a broken CLI fails this test at import time


@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code CLI not installed")
def test_skills_plugin_installs_from_the_marketplace_into_a_throwaway_config(tmp_path):
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(tmp_path)}

    def claude(*args):
        proc = subprocess.run(["claude", *args], capture_output=True, text=True, timeout=180, env=env, cwd=ROOT)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout

    claude("plugin", "marketplace", "add", str(ROOT))
    claude("plugin", "install", f"{SKILLS_NAME}@{NAME}")
    listing = claude("plugin", "list")
    assert f"{SKILLS_NAME}@{NAME}" in listing and "enabled" in listing


@pytest.mark.skipif(shutil.which("codex") is None, reason="Codex CLI not installed")
def test_codex_installs_the_skills_plugin_too(tmp_path):
    """Codex reads the Claude-compatible manifest and marketplace, so the skills-only plugin installs there unchanged."""
    env = {**os.environ, "CODEX_HOME": str(tmp_path)}

    def codex(*args):
        proc = subprocess.run(["codex", *args], capture_output=True, text=True, timeout=120, env=env, cwd=ROOT)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout

    codex("plugin", "marketplace", "add", str(ROOT))
    codex("plugin", "add", f"{SKILLS_NAME}@{NAME}")
    installed = next((tmp_path / "plugins" / "cache" / NAME / SKILLS_NAME).iterdir())
    assert {p.name for p in (installed / "skills").iterdir()} == COMMANDS | SKILLS
    assert not (installed / ".mcp.json").exists() and not (installed / ".codex.mcp.json").exists()


@pytest.mark.parametrize("plugin", [PLUGIN, SKILLS_PLUGIN], ids=["cassette", "cassette-skills"])
def test_icon_is_a_clean_square_png_that_both_manifests_point_at(plugin):
    """The directory takes a square PNG of 512 to 2048 px under 2 MB, without metadata or anything that looks like an archive."""
    manifest = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["icon"] == "./.claude-plugin/icon.png"
    data = (plugin / ".claude-plugin" / "icon.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR" and data.endswith(b"IEND\xaeB`\x82")
    width, height = struct.unpack(">II", data[16:24])
    assert width == height and 512 <= width <= 2048 and len(data) < 2 * 1024 * 1024
    chunks, i = [], 8
    while i < len(data):
        (n,) = struct.unpack(">I", data[i : i + 4])
        chunks.append(data[i + 4 : i + 8])
        i += 12 + n
    assert not {b"tEXt", b"iTXt", b"zTXt", b"eXIf"} & set(chunks)
    assert b"PK\x03\x04" not in data and b"PK\x05\x06" not in data


def test_both_plugins_ship_the_same_icon_and_codex_points_at_it():
    a = (PLUGIN / ".claude-plugin" / "icon.png").read_bytes()
    assert a == (SKILLS_PLUGIN / ".claude-plugin" / "icon.png").read_bytes()
    codex = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())["interface"]
    assert (PLUGIN / codex["composerIcon"]).read_bytes() == a and (PLUGIN / codex["logo"]).read_bytes() == a
    master = ROOT / "design" / "icons" / "owner" / "cassette-icon-1024.png"
    assert master.read_bytes() == a, "design/icons/owner/cassette-icon-1024.png is the master of the shipped icon"


def test_skills_never_install_fetch_or_suggest_other_plugins():
    """What the directory's review looks for ("needs a person's approval"): the skills only detect the CLI and explain; they run nothing that
    installs or fetches, mention no other plugin or marketplace, and send the reader only to the project's own pages."""
    banned = re.compile(r"pip|pipx|uvx|\buv\b|curl|wget|git clone|brew|conda|npm|marketplace|/plugin|sudo|chmod|crontab|launchctl|~/\.|export \w+=", re.I)
    for skill in COMMANDS | SKILLS:
        text = (SKILLS_PLUGIN / "skills" / skill / "SKILL.md").read_text()
        for command in _fenced_commands(text):
            assert command.startswith("cassette "), (skill, command)
            assert not banned.search(command), (skill, command)
        flat = " ".join(text.split())
        assert "Only give them the link" in flat and "do not open or fetch the link yourself" in flat, skill
        assert "prints anything else" in flat, skill  # another program may share the name
        assert "allowed-tools" not in text and "!`" not in text
    for md in SKILLS_PLUGIN.rglob("*.md"):
        assert "marketplace" not in md.read_text().lower(), md
        assert not re.search(r"/plugin\b", md.read_text()), md


def test_skills_agree_writes_with_the_user_before_creating_files():
    """The split command replaces an existing file silently, so the skills that use it must check first and ask."""
    for skill in ("splice", "fair-benchmark"):
        flat = " ".join((SKILLS_PLUGIN / "skills" / skill / "SKILL.md").read_text().split())
        assert "replaces an existing file without asking" in flat, skill
    flat = " ".join((SKILLS_PLUGIN / "skills" / "curate-screen" / "SKILL.md").read_text().split())
    assert "get the user's agreement before writing" in flat
    flat = " ".join((SKILLS_PLUGIN / "skills" / "dub" / "SKILL.md").read_text().split())
    assert "without asking" in flat and "--force" in flat

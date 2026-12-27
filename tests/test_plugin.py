"""The plugin in plugins/cassette, shared by Claude Code and Codex: structure, consistency with the server,
that both MCP configs start, and that the Claude bundle keeps to the Claude plugin directory's packaging rules."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tomllib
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
    # only plugin.json lives inside .claude-plugin/
    assert {p.name for p in (PLUGIN / ".claude-plugin").iterdir()} == {"plugin.json"}


def test_marketplace_points_at_plugin():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    (entry,) = market["plugins"]
    assert entry["name"] == NAME
    assert (ROOT / entry["source"]).resolve() == PLUGIN.resolve()
    assert market["owner"]["name"]


def test_public_urls_agree_everywhere():
    import tomllib

    claude = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    (entry,) = market["plugins"]
    urls = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["urls"]
    repo = claude["repository"]
    assert repo.startswith("https://github.com/") and not repo.endswith((".git", "/"))
    assert claude["homepage"] == entry["homepage"] == urls["Homepage"] == repo
    assert entry["repository"] == urls["Repository"] == repo


def test_codex_default_source_is_the_pinned_release_tag():
    """Codex launches the GitHub repo at v<version> (the package is not on PyPI yet); CASSETTE_SOURCE overrides it.
    The Claude Code config does not use this: it runs the vendored, locked bundle (see test_claude_bundle_*)."""
    codex = json.loads((PLUGIN / ".codex.mcp.json").read_text())["mcpServers"][NAME]
    (default,) = re.findall(r"\$\{CASSETTE_SOURCE:-([^}]*)\}", " ".join(codex["args"]))
    assert default == f"git+https://github.com/arunvenkatadri/cassette@v{__version__}"
    claude = (PLUGIN / ".mcp.json").read_text()
    assert "CASSETTE_SOURCE" not in claude and "uvx" not in claude and "git+" not in claude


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


def _claude_server_params(tmp_path: Path) -> tuple[StdioServerParameters, Path]:
    """The exact command from .mcp.json, run from a copy of the plugin folder in a separate project folder, the way Claude
    Code does it: ${CLAUDE_PLUGIN_ROOT} substituted, working directory elsewhere, CLAUDE_PROJECT_DIR set."""
    root = tmp_path / "plugin"
    shutil.copytree(PLUGIN, root, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
    project = tmp_path / "project"
    project.mkdir()
    cfg = json.loads((root / ".mcp.json").read_text())["mcpServers"][NAME]
    args = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(root)) for a in cfg["args"]]
    env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "CLAUDE_PROJECT_DIR": str(project)}
    return StdioServerParameters(command=cfg["command"], args=args, env=env, cwd=tmp_path), project


def _codex_server_params() -> StdioServerParameters:
    manifest = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())
    cfg = json.loads((PLUGIN / manifest["mcpServers"]).read_text())["mcpServers"][NAME]
    assert cfg["env_vars"] == ["CASSETTE_SOURCE"]
    args = [a.replace("uvx ", "uvx --refresh-package cassette-bio ") for a in cfg["args"]]
    env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "CASSETTE_SOURCE": str(ROOT)}
    return StdioServerParameters(command=cfg["command"], args=args, env=env)


async def _exercise(params: StdioServerParameters, design_arg: str) -> None:
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == NAME
            names = {t.name for t in (await session.list_tools()).tools}
            assert {"validate_design", "compare_screens", "make_splits", "export", "trace_provenance"} <= names
            result = await session.call_tool("validate_design", {"path": design_arg})
            assert json.loads(result.content[0].text)["ok"] is True


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
async def test_claude_mcp_config_starts_bundled_server(tmp_path, good_design):
    """Claude Code config: locked, vendored server. A relative path resolves against CLAUDE_PROJECT_DIR."""
    params, project = _claude_server_params(tmp_path)
    shutil.copy(good_design, project / "design.csv")
    await _exercise(params, "design.csv")
    assert not (tmp_path / "plugin" / ".venv").exists(), "--isolated must not leave an environment in the plugin folder"


@pytest.mark.skipif(shutil.which("uvx") is None, reason="uvx not installed")
async def test_codex_mcp_config_starts_server(good_design):
    """Codex config, run as written with CASSETTE_SOURCE = this checkout."""
    await _exercise(_codex_server_params(), str(good_design))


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
@pytest.mark.parametrize("target", [ROOT, PLUGIN])
def test_claude_plugin_validate(target):
    proc = subprocess.run(["claude", "plugin", "validate", str(target)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Validation passed" in proc.stdout


@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code CLI not installed")
def test_claude_plugin_validate_directory_profile():
    """The subset of the plugin directory's checks that Claude Code can run locally (needs Claude Code >= 2.1.305)."""
    cmd = ["claude", "plugin", "validate", str(PLUGIN), "--profile", "directory", "--strict"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if "unknown option" in proc.stderr + proc.stdout:
        pytest.skip("this Claude Code has no --profile directory")
    assert proc.returncode == 0, proc.stdout + proc.stderr


# --- the Claude Code bundle: packaging rules of the Claude plugin directory --------------------------------------
# (https://claude.com/docs/plugins/pre-submission-checklist). These test our own folder, not the directory's scanner.

KIB = 1024
IMAGE_SUFFIXES = {".png"}


def _bundle_files() -> list[Path]:
    return sorted(p for p in PLUGIN.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".venv" not in p.parts)


def test_bundle_is_in_sync_with_source():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_plugin_bundle.py"), "--check"], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr + "\nrun: python scripts/build_plugin_bundle.py"


def test_bundle_dependencies_are_a_subset_of_the_package_dependencies():
    def name(requirement: str) -> str:
        return re.match(r"[A-Za-z0-9_.-]+", requirement).group(0).lower().replace("_", "-")

    bundle = tomllib.loads((PLUGIN / "pyproject.toml").read_text())["project"]["dependencies"]
    package = {name(r) for r in tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]}
    for dep in bundle:
        assert name(dep) in package, f"{dep} is not a dependency of the package"
        assert "@" not in dep, "no URL dependencies in the bundle"


def test_bundle_pyproject_follows_lockfile_rules():
    cfg = tomllib.loads((PLUGIN / "pyproject.toml").read_text())
    assert "build-system" not in cfg and "tool" not in cfg
    assert "dynamic" not in cfg["project"]
    assert "requires-python" in cfg["project"]
    text = (PLUGIN / "pyproject.toml").read_text()
    assert "file:" not in text and "git+" not in text and "path =" not in text
    server = (PLUGIN / "server.py").read_text()
    assert "# /// script" not in server


def test_bundle_lockfile_uses_only_pypi_wheels():
    lock = tomllib.loads((PLUGIN / "uv.lock").read_text())
    assert lock["version"] >= 1
    for pkg in lock["package"]:
        if pkg["source"].get("virtual") == "." or pkg["source"].get("editable") == ".":
            continue  # the bundle project itself
        assert pkg["source"].get("registry") == "https://pypi.org/simple", pkg["name"]
        assert pkg.get("wheels"), f"{pkg['name']} has no wheel in uv.lock"
        for wheel in pkg["wheels"]:
            assert wheel["url"].startswith("https://files.pythonhosted.org/"), wheel["url"]
            assert wheel["hash"].startswith("sha256:")


def test_bundle_mcp_config_is_the_canonical_locked_launch():
    cfg = json.loads((PLUGIN / ".mcp.json").read_text())
    assert set(cfg) == {"mcpServers"} and set(cfg["mcpServers"]) == {NAME}
    server = cfg["mcpServers"][NAME]
    assert set(server) == {"command", "args"}, "no env: nothing may set PATH, UV_*, PYTHON* or similar"
    root = "${CLAUDE_PLUGIN_ROOT}"
    assert server["command"] == "uv"
    assert server["args"] == [
        "run", "--directory", root, "--project", root,
        "--frozen", "--isolated", "--no-dev", "--no-build", "--no-config", "--no-python-downloads",
        f"{root}/server.py",
    ]  # fmt: skip


def test_bundle_has_no_stray_environment_or_build_files():
    forbidden = {
        ".python-version", ".venv", "requirements.txt", "setup.py", "setup.cfg", "Dockerfile", "uv.toml",
        ".npmrc", ".yarnrc", ".yarnrc.yml", ".bunfig.toml", "bunfig.toml", ".DS_Store", ".gitmodules", ".gitattributes",
    }  # fmt: skip
    for path in PLUGIN.rglob("*"):
        if "__pycache__" in path.parts:
            continue  # Python writes these when the server runs from a checkout; git-ignored, never committed
        assert path.name not in forbidden, path
        assert not path.is_symlink(), path


def test_bundle_size_and_file_types():
    files = _bundle_files()
    assert len(files) <= 512, f"{len(files)} files; the directory holds a plugin with more than 512 for review"
    for path in files:
        size = path.stat().st_size
        if path.suffix in IMAGE_SUFFIXES:
            assert size < 2 * KIB * KIB, path  # listing icon: under 2 MB
        else:
            assert size < 256 * KIB, f"{path.relative_to(PLUGIN)} is {size} bytes; 256 KiB is the limit for one file"
            path.read_text()  # text only: must decode as UTF-8
    assert {p.suffix for p in files if p.suffix in IMAGE_SUFFIXES} <= IMAGE_SUFFIXES


def test_bundle_lockfile_has_headroom():
    """uv.lock is the file closest to the 256 KiB limit; adding a dependency can push it over."""
    size = (PLUGIN / "uv.lock").stat().st_size
    assert size < 256 * KIB - 4 * KIB, f"uv.lock is {size} bytes; limit is {256 * KIB}; drop a dependency before adding one"


def test_bundle_icon_is_a_square_png_within_limits():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    icon = (PLUGIN / manifest["icon"]).resolve()
    assert icon.is_relative_to(PLUGIN.resolve()) and icon.suffix == ".png"
    data = icon.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert width == height and 512 <= width <= 2048
    assert len(data) < 2 * KIB * KIB


def test_bundle_has_license_and_readme_for_the_directory():
    assert "Apache License" in (PLUGIN / "LICENSE").read_text()
    assert (PLUGIN / "LICENSE").read_text() == (ROOT / "LICENSE").read_text()
    readme = (PLUGIN / "README.md").read_text()
    prose = re.sub(r"```.*?```", "", readme, flags=re.S)
    assert len(prose.split()) >= 40
    # The README must disclose what the plugin runs, fetches and touches.
    for needle in ("pypi.org", "files.pythonhosted.org", "no sandbox", "uv.lock"):
        assert needle in readme, needle
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert set(manifest["network"]["hosts"]) == {"pypi.org", "files.pythonhosted.org"}
    for key in ("documentationUrl", "supportUrl", "privacyPolicyUrl"):
        assert manifest[key].startswith("https://github.com/arunvenkatadri/cassette")


def test_bundle_code_makes_no_network_calls():
    """Cassette's own code (the vendored copy) uses no HTTP or socket client; only uv fetches packages."""
    banned = re.compile(r"\b(urllib|requests|httpx|aiohttp|http\.client|socket|urlopen|ftplib|smtplib)\b")
    for path in [PLUGIN / "server.py", *(PLUGIN / "cassette").glob("*.py")]:
        assert not banned.search(path.read_text()), path


def test_bundle_has_no_cli_or_dataset_scripts():
    names = {p.name for p in (PLUGIN / "cassette").iterdir() if p.suffix == ".py"}
    assert "cli.py" not in names and "propose" not in {p.name for p in (PLUGIN / "cassette").iterdir()}


def test_missing_scanpy_gives_an_actionable_error(tmp_path, monkeypatch):
    """The bundle omits scanpy; reading 10x/loom/mtx must then say what to do, not fail with a bare ImportError."""
    from cassette.io import read_anndata

    monkeypatch.setitem(sys.modules, "scanpy", None)  # makes `import scanpy` raise ImportError
    with pytest.raises(ValueError, match=r"needs scanpy.*convert the file to \.h5ad"):
        read_anndata(tmp_path / "sample.h5")


def test_export_records_the_package_version_when_not_installed(monkeypatch):
    """In the bundle cassette-bio is not an installed distribution; the manifest must still carry its version."""
    from importlib import metadata

    import importlib

    from cassette._name import DISTRIBUTION

    export_module = importlib.import_module("cassette.export")  # `cassette.export` the name is the function

    real = metadata.version

    def fake(name):
        if name == DISTRIBUTION:
            raise metadata.PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(export_module, "version", fake)
    assert export_module.software_versions()[DISTRIBUTION] == __version__

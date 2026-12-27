"""The plugin in plugins/cassette, shared by Claude Code and Codex: structure, consistency with the server,
and that both MCP configs start."""

from __future__ import annotations

import json
import re
import shutil
import os
import subprocess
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


def test_default_mcp_source_is_the_pinned_release_tag():
    """The configs launch the GitHub repo at v<version> (the package is not on PyPI yet); both use the same default."""
    claude = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"][NAME]
    codex = json.loads((PLUGIN / ".codex.mcp.json").read_text())["mcpServers"][NAME]
    pattern = r"\$\{CASSETTE_SOURCE:-([^}]*)\}"
    (a,) = re.findall(pattern, " ".join(claude["args"]))
    (b,) = re.findall(pattern, " ".join(codex["args"]))
    assert a == b == f"git+https://github.com/arunvenkatadri/cassette@v{__version__}"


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
@pytest.mark.parametrize("target", [ROOT, PLUGIN])
def test_claude_plugin_validate(target):
    proc = subprocess.run(["claude", "plugin", "validate", str(target)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Validation passed" in proc.stdout
